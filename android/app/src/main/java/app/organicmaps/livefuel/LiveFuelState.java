package app.organicmaps.livefuel;

import androidx.annotation.Nullable;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

final class LiveFuelState
{
  final List<FuelState> fuels;

  LiveFuelState(List<FuelState> fuels)
  {
    this.fuels = Collections.unmodifiableList(new ArrayList<>(fuels));
  }

  static final class FuelState
  {
    final String code;
    final String status;
    final int reports;
    final int supporting;
    @Nullable final String validUntil;
    @Nullable final Double price;
    @Nullable final String lastReportAt;
    @Nullable final String priceAt;

    FuelState(String code, String status, int reports, @Nullable Double price, @Nullable String lastReportAt,
              @Nullable String priceAt, int supporting, @Nullable String validUntil)
    {
      this.code = code;
      this.status = status;
      this.reports = reports;
      this.supporting = supporting;
      this.validUntil = validUntil;
      this.price = price;
      this.lastReportAt = lastReportAt;
      this.priceAt = priceAt;
    }
  }
}
