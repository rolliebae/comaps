import UIKit

final class LiveFuelViewController: UIViewController {
  private static let codes = ["ai95", "ai92", "diesel"]
  private static let statuses = ["available", "queue", "low", "limited", "unavailable"]
  private let point: PlacePageData
  private let stop: LiveFuelStop?
  private let grade = UISegmentedControl(items: LiveFuelViewController.codes.map { L("livefuel_" + $0) })
  private let status = UILabel()
  private let meta = UILabel()
  private let refresh = UIButton(type: .system)
  private let report = UIButton(type: .system)
  private let addStop = UIButton(type: .system)
  private var state: LiveFuelResponse?
  private var request: Task<Void, Never>?
  private var timer: Timer?

  init?(data: PlacePageData) {
    guard !data.isMyPosition else { return nil }
    let coordinate = data.locationCoordinate
    let match = LiveFuelStop.match(latitude: coordinate.latitude, longitude: coordinate.longitude,
                                   title: data.previewData.title ?? "", secondary: data.previewData.secondaryTitle,
                                   isFuel: data.fuelStation, isBookmark: data.objectType == .bookmark,
                                   brand: data.fuelBrand)
    guard match != nil || data.fuelStation else { return nil }
    point = data
    stop = match
    super.init(nibName: nil, bundle: nil)
  }

  @available(*, unavailable)
  required init?(coder: NSCoder) { fatalError() }

  override func viewDidLoad() {
    super.viewDidLoad()
    let stack = UIStackView()
    stack.axis = .vertical
    stack.spacing = 10
    stack.isLayoutMarginsRelativeArrangement = true
    stack.directionalLayoutMargins = NSDirectionalEdgeInsets(top: 16, leading: 16, bottom: 16, trailing: 16)
    stack.translatesAutoresizingMaskIntoConstraints = false
    view.addSubview(stack)
    NSLayoutConstraint.activate([
      stack.topAnchor.constraint(equalTo: view.topAnchor),
      stack.bottomAnchor.constraint(equalTo: view.bottomAnchor),
      stack.leadingAnchor.constraint(equalTo: view.leadingAnchor),
      stack.trailingAnchor.constraint(equalTo: view.trailingAnchor)
    ])
    let title = UILabel()
    title.font = .preferredFont(forTextStyle: .headline)
    title.textColor = .label
    if let stop {
      title.text = String(format: L("livefuel_route"), stop.km, stop.label)
        + (stop.verified ? "" : L("livefuel_partner"))
    } else {
      title.text = L("livefuel_title")
    }
    status.font = .preferredFont(forTextStyle: .title3)
    status.textColor = .label
    meta.font = .preferredFont(forTextStyle: .footnote)
    meta.textColor = .secondaryLabel
    for label in [title, status, meta] {
      label.adjustsFontForContentSizeCategory = true
      label.numberOfLines = 0
    }
    grade.selectedSegmentIndex = 0
    grade.addAction(UIAction { [weak self] _ in self?.render() }, for: .valueChanged)
    [title, grade, status, meta].forEach { stack.addArrangedSubview($0) }

    func add(_ button: UIButton, _ key: String, _ style: UIButton.Configuration) {
      var config = style
      config.title = L("livefuel_" + key)
      config.cornerStyle = .medium
      button.configuration = config
      button.heightAnchor.constraint(greaterThanOrEqualToConstant: 44).isActive = true
      stack.addArrangedSubview(button)
    }
    if stop != nil {
      add(refresh, "refresh", .filled())
      refresh.addAction(UIAction { [weak self] _ in self?.update() }, for: .touchUpInside)
    }
    add(report, stop == nil ? "note" : "report", .tinted())
    report.showsMenuAsPrimaryAction = true
    report.menu = UIMenu(children: Self.statuses.map { value in
      UIAction(title: L("livefuel_status_" + value)) { [weak self] _ in self?.confirm(value) }
    })
    add(addStop, "add", .tinted())
    addStop.isHidden = !canAddStop
    addStop.addAction(UIAction { [weak self] _ in
      guard let self, self.canAddStop else { return }
      self.addStop.isHidden = true
      MWMPlacePageManagerHelper.routeAddStop(self.point)
    }, for: .touchUpInside)

    do {
      let sources = UIButton(type: .system)
      add(sources, "sources", .plain())
      let links = [("check", "https://gdebenz.ru/" + (stop?.area ?? "brand/rosneft")), ("grade", "https://gdebenz.ru/fuel/ai-95"),
                   ("official", "https://rosneft-azs.ru/stations"), ("reserve", "https://www.gdebenz.org/brand/rosneft"),
                   ("stops", LiveFuelService.base)]
      sources.showsMenuAsPrimaryAction = true
      let points = LiveFuelStop.stops.map { item in
        UIAction(title: String(format: L("livefuel_route"), item.km, item.label)) { [weak self] _ in
          guard let url = item.mapURL, DeepLinkHandler.shared.applicationDidOpenUrl(url) else {
            self?.meta.text = L("livefuel_gdebenz_open_failed")
            return
          }
        }
      }
      let external = links.map { key, link in
        UIAction(title: L("livefuel_link_" + key)) { [weak self] _ in
          guard let self else { return }
          let target = key == "stops" ? link + "/#fuel=" + self.code : link
          guard let url = URL(string: target) else { return }
          UIApplication.shared.open(url) { [weak self] success in
            if !success { self?.meta.text = L("livefuel_gdebenz_open_failed") }
          }
        }
      }
      let directory = UIAction(title: L("fuel_directory_near_point"), image: UIImage(systemName: "fuelpump")) { [weak self] _ in
        guard let self else { return }
        let c = self.point.locationCoordinate
        guard let url = LiveFuelService.directoryURL(grade: self.code, latitude: c.latitude, longitude: c.longitude)
        else { return }
        UIApplication.shared.open(url) { [weak self] success in
          if !success { self?.meta.text = L("livefuel_gdebenz_open_failed") }
        }
      }
      sources.menu = UIMenu(children: [directory, UIMenu(title: "М-4", options: .displayInline, children: points),
                                      UIMenu(title: "", options: .displayInline, children: external)])
    }
    render()
  }

  private var canAddStop: Bool {
    !point.isRoutePoint && MWMNavigationDashboardManager.shared().state != .hidden && MWMRouter.canAddIntermediatePoint()
  }

  override func viewWillAppear(_ animated: Bool) {
    super.viewWillAppear(animated)
    if request == nil { render() }
    timer?.invalidate()
    timer = Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { [weak self] _ in
      guard let self, self.request == nil, self.state != nil || self.stop == nil else { return }
      self.render()
    }
  }

  override func viewDidDisappear(_ animated: Bool) {
    super.viewDidDisappear(animated)
    timer?.invalidate()
    timer = nil
  }

  deinit {
    request?.cancel()
    timer?.invalidate()
  }

  private var code: String { Self.codes[grade.selectedSegmentIndex] }

  private var noteKey: String {
    let c = point.locationCoordinate
    return "LiveFuel.note.\(c.latitude).\(c.longitude).\(code)"
  }

  private func confirm(_ value: String) {
    let title = L("livefuel_" + code) + " · " + L("livefuel_status_" + value)
    let alert = UIAlertController(title: title, message: L(stop == nil ? "livefuel_local" : "livefuel_consent"),
                                  preferredStyle: .alert)
    if value != "unavailable" {
      alert.addTextField { field in
        field.placeholder = L("livefuel_optional_price")
        field.keyboardType = .decimalPad
      }
    }
    alert.addAction(UIAlertAction(title: L("cancel"), style: .cancel))
    alert.addAction(UIAlertAction(title: L(stop == nil ? "livefuel_save" : "livefuel_send"), style: .default) {
      [weak self, weak alert] _ in
      guard let self, let alert, self.view.window != nil else { return }
      let input = alert.textFields?.first?.text?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
      let price = LiveFuelObservation.price(input)
      guard input.isEmpty || price != nil else {
        self.meta.text = L("livefuel_invalid_price")
        return
      }
      let now = Date()
      let note = LiveFuelObservation(code: self.code, status: value, reports: 1, priceMedian: price,
                                     priceAt: price == nil ? nil : now, lastReportAt: now)
      if self.stop == nil {
        UserDefaults.standard.set(try? JSONEncoder().encode(note), forKey: self.noteKey)
        self.render()
      } else {
        self.update(report: note)
      }
    })
    present(alert, animated: true)
  }

  private func update(report observation: LiveFuelObservation? = nil) {
    guard let stop, request == nil else { return }
    status.text = L("livefuel_loading")
    meta.text = L("livefuel_cold_start")
    setLoading(true)
    request = Task { [weak self] in
      defer {
        self?.request = nil
        self?.setLoading(false)
      }
      do {
        let response = try await LiveFuelService.load(stop, report: observation)
        guard !Task.isCancelled else { return }
        self?.state = response
        self?.render()
      } catch {
        self?.state = nil
        let limited = (error as? LiveFuelService.Failure) == .rateLimited
        self?.status.text = L(limited ? "livefuel_limited_rate" : "livefuel_retry")
        self?.meta.text = L(observation == nil ? "livefuel_external" : "livefuel_not_sent")
      }
    }
  }

  private func setLoading(_ active: Bool) {
    grade.isEnabled = !active
    refresh.isEnabled = !active
    report.isEnabled = !active
    refresh.configuration?.showsActivityIndicator = active
  }

  private func render() {
    var row = state?.fuels.first { $0.code == code }
    if stop == nil, let bytes = UserDefaults.standard.data(forKey: noteKey) {
      row = try? JSONDecoder().decode(LiveFuelObservation.self, from: bytes)
      if LiveFuelObservation.minutes(row?.lastReportAt) == nil {
        UserDefaults.standard.removeObject(forKey: noteKey)
      }
    }
    if row?.isCurrent() == false { row = nil }
    guard let obs = row, let age = LiveFuelObservation.minutes(obs.lastReportAt),
          Self.statuses.contains(obs.status) else {
      let conflict = row?.status == "unknown" && (row?.reports ?? 0) > 0
      status.text = L(conflict ? "livefuel_conflict" : "livefuel_no_reports")
      meta.text = L(stop == nil ? "livefuel_local" : (state == nil ? "livefuel_prompt" : "livefuel_external"))
      return
    }
    var subtitle = String(format: L("livefuel_my_note"), age)
    if stop != nil {
      let supporting = obs.supportingReports ?? obs.reports
      subtitle = String(format: L("livefuel_community"), supporting, obs.reports, age)
    }
    var price = L("livefuel_no_price")
    if let amount = obs.priceMedian, amount > 0, amount <= 999.99, obs.status != "unavailable",
       let priceAge = LiveFuelObservation.minutes(obs.priceAt) {
      price = String(format: L("livefuel_price"), locale: Locale.current, amount)
      subtitle += String(format: L("livefuel_price_age"), priceAge)
    }
    status.text = L("livefuel_status_" + obs.status) + (obs.status == "unavailable" ? "" : " · " + price)
    meta.text = subtitle
  }
}
