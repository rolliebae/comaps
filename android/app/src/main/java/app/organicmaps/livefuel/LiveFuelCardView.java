package app.organicmaps.livefuel;

import android.content.Context;
import android.content.ContextWrapper;
import android.content.SharedPreferences;
import android.text.InputType;
import android.util.AttributeSet;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.app.AlertDialog;
import androidx.fragment.app.FragmentActivity;
import androidx.lifecycle.Observer;
import androidx.lifecycle.ViewModelProvider;
import app.organicmaps.R;
import app.organicmaps.sdk.bookmarks.data.MapObject;
import app.organicmaps.sdk.routing.RoutingController;
import app.organicmaps.widget.placepage.PlacePageViewModel;
import com.google.android.material.button.MaterialButton;
import java.time.Instant;
import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.Future;
import org.json.JSONException;
import org.json.JSONObject;

public class LiveFuelCardView extends LinearLayout
{
  private static final String[] CODES = {"ai95", "ai92", "diesel"};
  private static final String[] STATUSES = {"available", "queue", "low", "limited", "unavailable"};
  private static final int[] LABELS = {R.string.livefuel_status_available, R.string.livefuel_status_queue,
      R.string.livefuel_status_low, R.string.livefuel_status_limited, R.string.livefuel_status_unavailable};

  private final TextView mTitle;
  private final TextView mLocation;
  private final TextView mStatus;
  private final TextView mMeta;
  private final MaterialButton mGrade;
  private final MaterialButton mRefresh;
  private final MaterialButton mReport;
  private final MaterialButton mSources;
  private final MaterialButton mAdd;
  private final SharedPreferences mPrefs;
  private final Observer<MapObject> mObserver = this::select;
  private final Runnable mExpire = this::render;
  @Nullable private PlacePageViewModel mModel;
  @Nullable private MapObject mPoint;
  @Nullable private FuelStationSourceBinding.Binding mStop;
  @Nullable private LiveFuelState mState;
  @Nullable private AlertDialog mDialog;
  @Nullable private Future<?> mRequest;
  private int mGeneration;
  private int mGradeIndex;

  public LiveFuelCardView(@NonNull Context context)
  {
    this(context, null);
  }

  public LiveFuelCardView(@NonNull Context context, @Nullable AttributeSet attrs)
  {
    this(context, attrs, 0);
  }

  public LiveFuelCardView(@NonNull Context context, @Nullable AttributeSet attrs, int defStyleAttr)
  {
    super(context, attrs, defStyleAttr);
    setOrientation(VERTICAL);
    inflate(context, R.layout.livefuel_card_view, this);
    setVisibility(GONE);
    mPrefs = context.getSharedPreferences("livefuel-notes", Context.MODE_PRIVATE);
    mTitle = findViewById(R.id.livefuel_title);
    mLocation = findViewById(R.id.livefuel_location);
    mStatus = findViewById(R.id.livefuel_status);
    mMeta = findViewById(R.id.livefuel_meta);
    mGrade = findViewById(R.id.livefuel_grade);
    mRefresh = findViewById(R.id.livefuel_refresh);
    mReport = findViewById(R.id.livefuel_report);
    mSources = findViewById(R.id.livefuel_sources);
    mAdd = findViewById(R.id.livefuel_add);
    mRefresh.setOnClickListener(v -> request(null, null));
    mGrade.setOnClickListener(v -> chooseGrade());
    mReport.setOnClickListener(v -> chooseStatus());
    mSources.setOnClickListener(v -> chooseSource());
    mAdd.setOnClickListener(v -> {
      if (canAdd())
      {
        mAdd.setVisibility(GONE);
        RoutingController.get().addStop(mPoint);
      }
    });
  }

  @Override
  protected void onAttachedToWindow()
  {
    super.onAttachedToWindow();
    Context current = getContext();
    while (current instanceof ContextWrapper && !(current instanceof FragmentActivity))
      current = ((ContextWrapper) current).getBaseContext();
    if (current instanceof FragmentActivity activity)
    {
      mModel = new ViewModelProvider(activity).get(PlacePageViewModel.class);
      mModel.getMapObject().observe(activity, mObserver);
    }
  }

  @Override
  protected void onDetachedFromWindow()
  {
    if (mModel != null)
      mModel.getMapObject().removeObserver(mObserver);
    mModel = null;
    select(null);
    super.onDetachedFromWindow();
  }

  private void select(@Nullable MapObject point)
  {
    ++mGeneration;
    removeCallbacks(mExpire);
    if (mDialog != null)
      mDialog.dismiss();
    if (mRequest != null)
      mRequest.cancel(true);
    mRequest = null;
    mPoint = point;
    mState = null;
    mGradeIndex = 0;
    mStop = point == null ? null : FuelStationSourceBinding.find(point);
    if (point == null || (mStop == null && !point.isFuelStation()))
    {
      setVisibility(GONE);
      return;
    }
    boolean shared = mStop != null;
    setVisibility(VISIBLE);
    mTitle.setText(shared ? getContext().getString(R.string.livefuel_route, mStop.kilometer, mStop.rosneftStationId)
                          : getContext().getString(R.string.livefuel_title));
    mLocation.setVisibility(shared ? VISIBLE : GONE);
    if (shared)
      mLocation.setText(mStop.address + (mStop.officialIdentityVerified ? "" : getContext().getString(R.string.livefuel_partner)));
    mReport.setText(shared ? R.string.livefuel_report : R.string.livefuel_note);
    mRefresh.setVisibility(shared ? VISIBLE : GONE);
    mSources.setVisibility(VISIBLE);
    mAdd.setVisibility(canAdd() ? VISIBLE : GONE);
    busy(false);
    render();
  }

  private boolean canAdd()
  {
    RoutingController router = RoutingController.get();
    return mPoint != null && (router.isPlanning() || router.isNavigating()) && router.isStopPointAllowed()
        && !router.isRoutePoint(mPoint) && !MapObject.same(mPoint, router.getStartPoint())
        && !MapObject.same(mPoint, router.getEndPoint());
  }

  private String[] grades()
  {
    return getResources().getStringArray(R.array.livefuel_grades);
  }

  private void chooseGrade()
  {
    mDialog = new AlertDialog.Builder(getContext()).setTitle(R.string.livefuel_choose_fuel)
        .setItems(grades(), (d, index) -> {
          mGradeIndex = index;
          render();
        }).show();
  }

  private void chooseStatus()
  {
    var labels = new String[LABELS.length];
    for (int i = 0; i < LABELS.length; i++)
      labels[i] = getContext().getString(LABELS[i]);
    mDialog = new AlertDialog.Builder(getContext()).setTitle(grades()[mGradeIndex])
        .setItems(labels, (d, index) -> confirm(index)).show();
  }

  private void confirm(int index)
  {
    final int generation = mGeneration;
    final boolean priced = !"unavailable".equals(STATUSES[index]);
    EditText price = new EditText(getContext());
    price.setHint(R.string.livefuel_optional_price);
    price.setSingleLine();
    price.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
    var builder = new AlertDialog.Builder(getContext())
        .setTitle(grades()[mGradeIndex] + " · " + getContext().getString(LABELS[index]))
        .setMessage(mStop == null ? R.string.livefuel_local : R.string.livefuel_consent)
        .setNegativeButton(android.R.string.cancel, null)
        .setPositiveButton(mStop == null ? R.string.livefuel_save : R.string.livefuel_send, null);
    if (priced)
      builder.setView(price);
    AlertDialog dialog = builder.create();
    mDialog = dialog;
    dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
      if (generation != mGeneration || mPoint == null)
        return;
      String input = price.getText().toString().trim();
      Double amount = priced ? FuelPolicy.price(input) : null;
      if (priced && !input.isEmpty() && amount == null)
      {
        price.setError(getContext().getString(R.string.livefuel_invalid_price));
        return;
      }
      dialog.dismiss();
      if (mStop == null)
        saveNote(STATUSES[index], amount);
      else
        request(STATUSES[index], amount);
    }));
    dialog.show();
  }

  private void chooseSource()
  {
    var stop = mStop;
    if (mPoint == null)
      return;
    // Use the selected station, never the device location. Fragments stay in the browser.
    String directory = LiveFuelClient.BASE + "/#view=ru&fuel=" + CODES[mGradeIndex]
        + "&near=" + mPoint.getLat() + "," + mPoint.getLon();
    String[] links = {stop == null ? GdeBenzRouteIntegration.ROSNEFT_URL : stop.gdeBenzPrimaryUrl,
        GdeBenzRouteIntegration.AI95_URL, FuelStationSourceBinding.ROSNEFT_STATIONS_URL,
        GdeBenzRouteIntegration.RESERVE_ROSNEFT_URL, LiveFuelClient.BASE + "/#fuel=" + CODES[mGradeIndex], directory};
    var stops = FuelStationSourceBinding.stops();
    String[] sources = getResources().getStringArray(R.array.livefuel_links);
    String[] items = new String[stops.length + sources.length];
    for (int i = 0; i < stops.length; i++)
      items[i] = getContext().getString(R.string.livefuel_route, stops[i].kilometer, stops[i].rosneftStationId);
    System.arraycopy(sources, 0, items, stops.length, sources.length);
    mDialog = new AlertDialog.Builder(getContext()).setTitle(R.string.livefuel_sources)
        .setItems(items, (d, i) -> {
          if (i < stops.length)
            GdeBenzRouteIntegration.showStop(getContext(), stops[i]);
          else
            GdeBenzRouteIntegration.open(getContext(), links[i - stops.length], stop);
        }).show();
  }

  private void busy(boolean loading)
  {
    findViewById(R.id.livefuel_progress).setVisibility(loading ? VISIBLE : GONE);
    mGrade.setEnabled(!loading);
    mRefresh.setEnabled(!loading);
    mReport.setEnabled(!loading);
  }

  private void request(@Nullable String status, @Nullable Double price)
  {
    var stop = mStop;
    if (stop == null || mRequest != null)
      return;
    final int generation = ++mGeneration;
    removeCallbacks(mExpire);
    busy(true);
    mStatus.setText(R.string.livefuel_loading);
    mMeta.setText(R.string.livefuel_cold_start);
    LiveFuelClient.Callback callback = (state, limited) -> {
      if (generation != mGeneration || !isAttachedToWindow())
        return;
      mRequest = null;
      busy(false);
      mState = state;
      if (state == null)
      {
        mStatus.setText(limited ? R.string.livefuel_limited_rate : R.string.livefuel_retry);
        mMeta.setText(status == null ? R.string.livefuel_external : R.string.livefuel_not_sent);
        return;
      }
      render();
    };
    mRequest = status == null ? LiveFuelClient.load(stop, callback)
                              : LiveFuelClient.submit(stop, clientKey(stop.id), CODES[mGradeIndex], status, price, callback);
  }

  private String clientKey(int id)
  {
    String key = "key-" + id;
    long day = System.currentTimeMillis() / 86400000L;
    String value = mPrefs.getString(key, null);
    if (value == null || mPrefs.getLong(key + "-day", -1) != day)
    {
      value = UUID.randomUUID().toString();
      mPrefs.edit().putString(key, value).putLong(key + "-day", day).apply();
    }
    return value;
  }

  private String noteKey()
  {
    return "note-" + mPoint.getLat() + "-" + mPoint.getLon() + "-" + CODES[mGradeIndex];
  }

  private void saveNote(String status, @Nullable Double price)
  {
    try
    {
      String note = new JSONObject().put("status", status).put("price", price)
          .put("time", Instant.now().toString()).toString();
      mPrefs.edit().putString(noteKey(), note).apply();
      render();
    }
    catch (JSONException e)
    {
      mStatus.setText(R.string.livefuel_invalid_price);
    }
  }

  @Nullable
  private LiveFuelState.FuelState selectedFuel()
  {
    if (mStop != null)
    {
      if (mState != null)
        for (var entry : mState.fuels)
          if (entry.code.equals(CODES[mGradeIndex]))
            return entry;
      return null;
    }
    String key = noteKey();
    String raw = mPrefs.getString(key, null);
    if (raw == null)
      return null;
    try
    {
      JSONObject note = new JSONObject(raw);
      String time = note.getString("time");
      if (FuelPolicy.ageMinutes(time, Instant.now()) >= 0)
        return new LiveFuelState.FuelState(CODES[mGradeIndex], note.getString("status"), 1,
                                           FuelPolicy.price(note.optString("price", "")), time, time, 1, null);
    }
    catch (JSONException ignored) {}
    mPrefs.edit().remove(key).apply();
    return null;
  }

  private void render()
  {
    removeCallbacks(mExpire);
    if (mPoint == null)
      return;
    mGrade.setText(grades()[mGradeIndex] + " ▾");
    var fuel = selectedFuel();
    Instant now = Instant.now();
    if (fuel != null && (fuel.reports == 0 || FuelPolicy.expired(fuel.validUntil, now)))
      fuel = null;
    long age = fuel == null ? -1 : FuelPolicy.ageMinutes(fuel.lastReportAt, now);
    int index = fuel == null ? -1 : Arrays.asList(STATUSES).indexOf(fuel.status);
    if (age < 0 || index < 0)
    {
      boolean conflict = fuel != null && "unknown".equals(fuel.status) && fuel.validUntil != null;
      if (conflict)
        postDelayed(mExpire, 15000);
      mStatus.setText(conflict ? R.string.livefuel_conflict : R.string.livefuel_no_reports);
      mMeta.setText(mStop == null ? R.string.livefuel_local : mState == null ? R.string.livefuel_prompt
                                                                             : R.string.livefuel_external);
      return;
    }
    long costAge = FuelPolicy.ageMinutes(fuel.priceAt, now);
    boolean priced = fuel.price != null && costAge >= 0 && !"unavailable".equals(fuel.status);
    String price = priced ? getContext().getString(R.string.livefuel_price, fuel.price)
                          : getContext().getString(R.string.livefuel_no_price);
    mStatus.setText(getContext().getString(LABELS[index]) + ("unavailable".equals(fuel.status) ? "" : "  ·  " + price));
    String meta = mStop == null ? getContext().getString(R.string.livefuel_my_note, age)
        : getContext().getString(R.string.livefuel_community, fuel.supporting, fuel.reports, age);
    if (priced)
      meta += getContext().getString(R.string.livefuel_price_age, costAge);
    mMeta.setText(meta);
    postDelayed(mExpire, 15000);
  }
}
