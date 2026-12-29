package app.organicmaps.livefuel;

import android.os.Handler;
import android.os.Looper;
import androidx.annotation.Nullable;
import app.organicmaps.sdk.downloader.Android7RootCertificateWorkaround;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

final class LiveFuelClient
{
  static final String BASE = "https://comaps-livefuel-m4.onrender.com";
  private static final ExecutorService EXECUTOR = Executors.newFixedThreadPool(2);
  private static final Handler MAIN = new Handler(Looper.getMainLooper());

  private LiveFuelClient() {}

  interface Callback
  {
    void onResult(@Nullable LiveFuelState state, boolean rateLimited);
  }

  static Future<?> load(FuelStationSourceBinding.Binding stop, Callback callback)
  {
    return request(stop, null, null, callback);
  }

  static Future<?> submit(FuelStationSourceBinding.Binding stop, String key, String code,
                          String status, @Nullable Double price, Callback callback)
  {
    try
    {
      JSONObject fuel = new JSONObject().put("type", code).put("availability", status).put("price", price);
      JSONObject body = new JSONObject().put("station_id", stop.id).put("route_stop_id", stop.routeId)
          .put("observed_at", Instant.now().toString()).put("platform", "android").put("general_status", status)
          .put("fuels", new JSONArray().put(fuel));
      return request(stop, key, body.toString(), callback);
    }
    catch (JSONException e)
    {
      throw new IllegalArgumentException(e);
    }
  }

  private static Future<?> request(FuelStationSourceBinding.Binding stop, @Nullable String key,
                                   @Nullable String body, Callback callback)
  {
    return EXECUTOR.submit(() -> {
      HttpURLConnection connection = null;
      try
      {
        String path = body == null ? "/stations/" + stop.id : "/reports";
        connection = (HttpURLConnection) new URL(BASE + "/api/v1" + path).openConnection();
        Android7RootCertificateWorkaround.applyFixIfNeeded(connection);
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(12000);
        connection.setReadTimeout(85000); // The pilot may cold-start after an idle period.
        connection.setUseCaches(false);
        connection.setRequestProperty("Accept", "application/json");
        if (body != null)
        {
          connection.setRequestMethod("POST");
          connection.setRequestProperty("Content-Type", "application/json");
          connection.setRequestProperty("X-Device-Id", key);
          connection.setDoOutput(true);
          byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
          connection.setFixedLengthStreamingMode(bytes.length);
          try (var out = connection.getOutputStream())
          {
            out.write(bytes);
          }
        }
        int status = connection.getResponseCode();
        if (status != (body == null ? 200 : 201))
        {
          MAIN.post(() -> callback.onResult(null, status == 429));
          return;
        }
        try (var in = connection.getInputStream(); var out = new ByteArrayOutputStream())
        {
          byte[] bytes = new byte[4096];
          int n;
          while ((n = in.read(bytes)) != -1)
          {
            if (out.size() + n > 32768 || Thread.currentThread().isInterrupted())
              throw new IOException("Invalid response size or request cancelled");
            out.write(bytes, 0, n);
          }
          JSONObject response = new JSONObject(out.toString("UTF-8"));
          LiveFuelState value = parse(stop, body == null ? response : response.getJSONObject("station"));
          MAIN.post(() -> callback.onResult(value, false));
        }
      }
      catch (IOException | JSONException | RuntimeException e)
      {
        MAIN.post(() -> callback.onResult(null, false));
      }
      finally
      {
        if (connection != null)
          connection.disconnect();
      }
    });
  }

  private static LiveFuelState parse(FuelStationSourceBinding.Binding stop, JSONObject station) throws JSONException
  {
    if (station.getInt("id") != stop.id || !stop.routeId.equals(station.getString("route_stop_id"))
        || !"RUB".equals(station.getString("currency")) || !"community".equals(station.getString("source")))
      throw new JSONException("Unexpected station or unit");
    JSONArray rows = station.getJSONArray("fuels");
    var fuels = new ArrayList<LiveFuelState.FuelState>();
    for (int i = 0; i < rows.length(); ++i)
    {
      JSONObject row = rows.getJSONObject(i);
      String code = row.getString("code");
      if (!"ai95".equals(code) && !"ai92".equals(code) && !"diesel".equals(code))
        continue;
      int count = row.getInt("reports");
      int supporting = row.optInt("supporting_reports", count);
      if (count < 0 || supporting < 0 || supporting > count)
        throw new JSONException("Invalid vote counts");
      for (var existing : fuels)
        if (existing.code.equals(code))
          throw new JSONException("Duplicate grade");
      Double price = FuelPolicy.price(row.optString("price_median", ""));
      fuels.add(new LiveFuelState.FuelState(code, row.getString("status"), count,
                                            price, row.optString("last_report_at", null),
                                            row.optString("price_at", null), supporting,
                                            row.optString("valid_until", null)));
    }
    if (fuels.size() != 3)
      throw new JSONException("Missing grade");
    return new LiveFuelState(fuels);
  }
}
