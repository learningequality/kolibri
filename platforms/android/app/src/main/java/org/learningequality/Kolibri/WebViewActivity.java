package org.learningequality.Kolibri;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.drawable.AnimatedVectorDrawable;
import android.graphics.drawable.Drawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.Nullable;
import androidx.annotation.StringRes;
import androidx.annotation.VisibleForTesting;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.lifecycle.Lifecycle;
import androidx.webkit.ScriptHandler;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import com.chaquo.python.Python;
import com.google.android.gms.tasks.Tasks;
import com.google.android.material.chip.Chip;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.play.agesignals.AgeSignalsAccessRequest;
import com.google.android.play.agesignals.AgeSignalsAccessResult;
import com.google.android.play.agesignals.AgeSignalsManager;
import com.google.android.play.agesignals.AgeSignalsManagerFactory;
import com.google.android.play.agesignals.AgeSignalsRequest;
import com.google.android.play.agesignals.AgeSignalsResult;
import com.google.android.play.agesignals.ApplicableAgeFeaturesRequest;
import com.google.android.play.agesignals.model.AgeSignalsStatus;
import com.google.android.play.agesignals.model.ApplicableAgeFeature;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;
import org.json.JSONObject;
import org.learningequality.Kolibri.discovery.DiscoveredServer;
import org.learningequality.Kolibri.discovery.ServerDiscovery;
import org.learningequality.Kolibri.util.FileChooserUtils;
import org.learningequality.Kolibri.util.PickedFiles;

/**
 * Main activity that displays Kolibri in a WebView using HTTP + Service Worker
 *
 * <p>Waits for the HTTP server, then calls Python to build an initialization URL with auth token.
 * Restores the user's last page via the saved path in SharedPreferences.
 *
 * <p>Android stops the server service once the app has been idle. The page is frozen while the
 * activity is stopped, and reloaded only when it has to be — a new port, or a failed load.
 */
public class WebViewActivity extends AppCompatActivity {
  private static final String TAG = "WebViewActivity";
  private static final int REQUEST_NOTIFICATION_PERMISSION = 1001;
  private static final int REQUEST_STORAGE_PERMISSION = 1002;
  private static final String LOOPBACK_IP = "127.0.0.1";
  private static final String LOCALHOST = "localhost";

  private WebView webView;
  private OnBackPressedCallback backNavigationCallback;
  private KolibriJavascriptBridge bridge;
  private FrameLayout fullscreenContainer;
  private View splashContainer;
  private View serverStrip;
  private Chip serverChip;
  private ServerSheet serverSheet;
  private List<DiscoveredServer> nearbyServers = Collections.emptyList();
  @Nullable private ServerDiscovery.Watch nearbyWatch;
  @Nullable private ServerSheet launchSheet;
  private boolean discovering;
  private boolean routeWhenFound;
  @Nullable private Runnable pendingLaunchRoute;
  private boolean shouldClearHistory;

  /**
   * The location this load is restoring, held from when it was issued: the landed page's own
   * doUpdateVisitedHistory overwrites the saved one before onPageFinished runs.
   */
  private String pendingRestoreLocation;

  private ScriptHandler restoreScript;

  private boolean mainFrameLoadFailed;
  private DiscoveredServer currentServer;
  private ValueCallback<Uri[]> pendingFilePickerCallback;
  private ActivityResultLauncher<String[]> filePickerLauncher;
  private final ExecutorService fileExecutor = Executors.newCachedThreadPool();

  private final ServerSheet.Listener serverSheetListener =
      new ServerSheet.Listener() {
        @Override
        public void onLocal() {
          if (currentServer != null
              || !ServerSelection.LOCAL.equals(ServerSelection.get(WebViewActivity.this))) {
            showLocal();
          } else if (mainFrameLoadFailed) {
            reloadLocal();
          }
        }

        @Override
        public void onRemote(DiscoveredServer server) {
          if (mainFrameLoadFailed || !server.equals(currentServer)) {
            showRemote(server);
          }
        }

        @Override
        public void onSearch() {
          discoverServers();
        }
      };

  @Override
  protected void onCreate(Bundle savedInstanceState) {
    super.onCreate(savedInstanceState);
    setContentView(R.layout.activity_webview);

    applyEdgeToEdgeInsets();
    requestNotificationPermission();
    requestLegacyStoragePermission();
    setupSplash();
    setupWebView();
    setupServerChip();
    setupBackNavigation();
    loadKolibri();
    requestAgeSignals();
    if (!ServerSelection.LOCAL.equals(ServerSelection.get(this))) {
      discoverAtLaunch();
    }
  }

  @Override
  protected void onStart() {
    super.onStart();
    nearbyWatch =
        ServerDiscovery.getInstance(this)
            .watch(found -> runOnUiThread(() -> onNearbyServersChanged(found)));
    if (pendingLaunchRoute != null) {
      Runnable launchRoute = pendingLaunchRoute;
      pendingLaunchRoute = null;
      launchRoute.run();
    }
    if (ServerSelection.LOCAL.equals(ServerSelection.get(this))) {
      // Restart the server service if Android stopped it while the app was idle
      startLocalServer();
    }
    // LiveData does not re-deliver an unchanged value on returning to STARTED, so nothing else
    // would thaw a page whose server never went away.
    if (currentServer != null || isLocalServerReady()) {
      resumeWebView();
    }
  }

  @Override
  protected void onStop() {
    super.onStop();
    nearbyWatch.stop();
    nearbyWatch = null;
    pauseWebView();
    CookieManager.getInstance().flush();
  }

  /**
   * Keeps the page from issuing requests while the server may be away. {@code pauseTimers()} is
   * process-wide — fine with a single WebView — and stops the heartbeat's setTimeout chain without
   * stopping event-driven JS, so a file-chooser result still lands.
   */
  private void pauseWebView() {
    if (webView != null) {
      webView.onPause();
      webView.pauseTimers();
    }
  }

  private void resumeWebView() {
    if (webView != null) {
      webView.resumeTimers();
      webView.onResume();
    }
  }

  /**
   * Android 15+ enforces edge-to-edge for targetSdk>=35. With edge-to-edge, adjustResize
   * delivers IME insets instead of resizing the window.
   */
  private void applyEdgeToEdgeInsets() {
    View root = findViewById(R.id.root_container);
    ViewCompat.setOnApplyWindowInsetsListener(
        root,
        (v, windowInsets) -> {
          int insetTypes =
              WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout();
          if (Build.VERSION.SDK_INT >= 35) {
            insetTypes |= WindowInsetsCompat.Type.ime();
          }
          Insets insets = windowInsets.getInsets(insetTypes);
          v.setPadding(insets.left, insets.top, insets.right, insets.bottom);
          return WindowInsetsCompat.CONSUMED;
        });
  }

  /** Request POST_NOTIFICATIONS permission on Android 13+ */
  private void requestNotificationPermission() {
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
      if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
          != PackageManager.PERMISSION_GRANTED) {
        Log.d(TAG, "Requesting POST_NOTIFICATIONS permission");
        ActivityCompat.requestPermissions(
            this,
            new String[] {Manifest.permission.POST_NOTIFICATIONS},
            REQUEST_NOTIFICATION_PERMISSION);
      }
    }
  }

  /**
   * Request WRITE_EXTERNAL_STORAGE on API 24-28, needed for downloads below MediaStore's API 29
   * floor.
   */
  private void requestLegacyStoragePermission() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q
        && ContextCompat.checkSelfPermission(this, Manifest.permission.WRITE_EXTERNAL_STORAGE)
            != PackageManager.PERMISSION_GRANTED) {
      Log.d(TAG, "Requesting WRITE_EXTERNAL_STORAGE permission");
      ActivityCompat.requestPermissions(
          this,
          new String[] {Manifest.permission.WRITE_EXTERNAL_STORAGE},
          REQUEST_STORAGE_PERMISSION);
    }
  }

  private void requestAgeSignals() {
    try {
      AgeSignalsManager manager = AgeSignalsManagerFactory.create(getApplicationContext());
      manager
          .getApplicableAgeFeatures(ApplicableAgeFeaturesRequest.builder().build())
          .onSuccessTask(
              applicable ->
                  !isDestroyed()
                          && applicable.features().contains(ApplicableAgeFeature.MANDATORY_SHARING)
                      ? manager.requestAgeSignalsAccess(
                          AgeSignalsAccessRequest.builder().setActivity(this).build())
                      : Tasks.<AgeSignalsAccessResult>forCanceled())
          .onSuccessTask(
              access ->
                  Objects.equals(access.ageSignalsStatus(), AgeSignalsStatus.SHARED)
                      ? manager.checkAgeSignals(AgeSignalsRequest.builder().build())
                      : Tasks.<AgeSignalsResult>forCanceled())
          .addOnFailureListener(WebViewActivity::logAgeSignalsFailure);
    } catch (RuntimeException e) {
      logAgeSignalsFailure(e);
    }
  }

  private static void logAgeSignalsFailure(Exception e) {
    Log.d(TAG, "Age signals request failed", e);
  }

  /** Start the animated splash screen and set version text. */
  private void setupSplash() {
    splashContainer = findViewById(R.id.splash_container);

    ImageView splashImage = findViewById(R.id.splash_image);
    Drawable drawable = splashImage.getDrawable();
    if (drawable instanceof AnimatedVectorDrawable) {
      ((AnimatedVectorDrawable) drawable).start();
    }

    TextView versionText = findViewById(R.id.version_text);
    versionText.setText(BuildConfig.VERSION_NAME);
  }

  /**
   * Setup back navigation using OnBackPressedCallback. Handles WebView history navigation before
   * exiting activity.
   */
  private void setupBackNavigation() {
    backNavigationCallback =
        new OnBackPressedCallback(false) {
          @Override
          public void handleOnBackPressed() {
            webView.goBack();
          }
        };
    getOnBackPressedDispatcher().addCallback(this, backNavigationCallback);
  }

  private void setupWebView() {
    filePickerLauncher =
        registerForActivityResult(
            new ActivityResultContracts.OpenDocument(),
            uri -> {
              ValueCallback<Uri[]> callback = pendingFilePickerCallback;
              pendingFilePickerCallback = null;
              if (callback == null) {
                return;
              }
              if (uri == null) {
                callback.onReceiveValue(null);
                return;
              }
              deliverPickedFile(callback, uri);
            });

    if (BuildConfig.DEBUG) {
      WebView.setWebContentsDebuggingEnabled(true);
    }

    this.webView = findViewById(R.id.webview);
    fullscreenContainer = findViewById(R.id.fullscreen_container);
    WebSettings settings = webView.getSettings();

    // Enable cookies and ensure persistence
    CookieManager cookieManager = CookieManager.getInstance();
    cookieManager.setAcceptCookie(true);
    cookieManager.setAcceptThirdPartyCookies(webView, false);

    // Enable DOM storage (localStorage/sessionStorage) for Kolibri web app
    settings.setDomStorageEnabled(true);
    settings.setJavaScriptEnabled(true);

    // Kolibri servers are plain HTTP — no mixed content needed
    settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);

    // No file:// or content:// access needed — Kolibri loads via http://
    settings.setAllowFileAccess(false);
    settings.setAllowContentAccess(false);

    webView.setWebChromeClient(
        new KolibriWebChromeClient(this, fullscreenContainer) {
          @Override
          public boolean onShowFileChooser(
              WebView wv, ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams params) {
            if (pendingFilePickerCallback != null) {
              pendingFilePickerCallback.onReceiveValue(null);
            }
            pendingFilePickerCallback = callback;
            filePickerLauncher.launch(FileChooserUtils.toPickerMimeTypes(params.getAcceptTypes()));
            return true;
          }
        });

    bridge = new KolibriJavascriptBridge(this, webView);
    webView.addJavascriptInterface(bridge, "Kolibri");

    webView.setWebViewClient(
        new WebViewClient() {
          @Override
          public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (loadsInApp(uri.getHost())) {
              return false;
            }
            try {
              Intent intent = new Intent(Intent.ACTION_VIEW, uri);
              startActivity(intent);
            } catch (ActivityNotFoundException e) {
              Log.e(TAG, "No activity found to handle URL: " + uri, e);
            }
            return true;
          }

          @Override
          public void onPageStarted(WebView view, String url, Bitmap favicon) {
            // Same-document (hash) navigations never reach here, so a route change cannot clear
            // a load failure.
            mainFrameLoadFailed = false;
          }

          @Override
          public void onPageCommitVisible(WebView view, String url) {
            // Posted only once a new document commits. WebView 66 posts onPageStarted when a
            // navigation starts, and onPageFinished also follows same-document navigations.
            if (shouldClearHistory) {
              view.clearHistory();
              shouldClearHistory = false;
            }
          }

          @Override
          public void onPageFinished(WebView view, String url) {
            // Injecting from onPageStarted doesn't reliably land in the new document on older
            // WebView builds (the script can still run against the outgoing page), which drops
            // the download-name hook and loses filenames on blob: downloads. onPageFinished
            // guarantees the new document is committed before the script runs.
            view.evaluateJavascript(
                "if (!window.__kolibriDownloadNameHook) {"
                    + "window.__kolibriDownloadNameHook = true;"
                    + "window.print = () => window.Kolibri.print();"
                    + "document.addEventListener('click', function(e) {"
                    + "var a = e.target.closest && e.target.closest('a[download]');"
                    + "if (a) { window.Kolibri.notePendingDownloadName(a.getAttribute('download')); }"
                    + "}, true);"
                    + "}",
                null);
            // Hide splash when a real Kolibri page finishes loading
            if (url != null && loadsInApp(Uri.parse(url).getHost())) {
              hideSplash();
            }
            if (restoreScript != null) {
              restoreScript.remove();
              restoreScript = null;
            }
            String restoreUrl = WebViewLocation.restoreUrlFor(url, pendingRestoreLocation);
            pendingRestoreLocation = null;
            // Saved before the restore is injected: doUpdateVisitedHistory firing for a
            // script-initiated hash navigation is not a documented guarantee.
            WebViewLocation.save(WebViewActivity.this, restoreUrl == null ? url : restoreUrl);
            if (restoreUrl != null) {
              // location.replace, not loadUrl: a hash-only load pushes a history entry, so the
              // first Back would land on the default route this page opened at.
              // Guarded on the live location, which `url` cannot speak for: the page's router may
              // reach the saved route between this load finishing and the script running, and
              // replacing a route with itself makes vue-router reject the navigation.
              // Reloaded because vue-router 3.6 drops a hash change made before its first route
              // resolves, then writes that route back over it.
              // WebView 66 keeps the replaced entry in Back history across the reload.
              String quoted = JSONObject.quote(restoreUrl);
              shouldClearHistory = true;
              view.evaluateJavascript(
                  "if (location.href !== "
                      + quoted
                      + ") { location.replace("
                      + quoted
                      + "); location.reload(); } else { false }",
                  result -> {
                    if ("false".equals(result)) {
                      shouldClearHistory = false;
                    }
                  });
            }
            backNavigationCallback.setEnabled(view.canGoBack());
          }

          @Override
          public void onReceivedError(
              WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) {
              mainFrameLoadFailed = true;
            }
          }

          @Override
          public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
            // Kolibri's router is in hash mode: route changes are same-document and never reach
            // onPageStarted.
            WebViewLocation.save(WebViewActivity.this, url);
            backNavigationCallback.setEnabled(view.canGoBack());
            trustCommittedPage(url);
          }
        });

    webView.setDownloadListener(this::handleDownload);
  }

  /** Copying takes as long as the file is big, so it happens off the UI thread. */
  private void deliverPickedFile(ValueCallback<Uri[]> callback, Uri picked) {
    fileExecutor.execute(
        () -> {
          Uri copy = PickedFiles.copyToPrivateCache(this, picked);
          runOnUiThread(() -> callback.onReceiveValue(copy == null ? null : new Uri[] {copy}));
        });
  }

  private void handleDownload(
      String url,
      String userAgent,
      String contentDisposition,
      String mimetype,
      long contentLength) {
    Uri uri = Uri.parse(url);
    String scheme = uri.getScheme();
    boolean inPage = "blob".equals(scheme) || "data".equals(scheme);
    if (!inPage && !"http".equals(scheme) && !"https".equals(scheme)) {
      Log.w(TAG, "Unsupported download scheme, skipping: " + url);
      return;
    }
    String filename = resolveFilename(url, contentDisposition, mimetype);
    bridge.whenDownloadAllowed(
        filename,
        () -> {
          bridge.announceDownloadStarted(filename);
          if (inPage) {
            bridge.allowBlob(filename);
            saveBlobDownload(url, filename, mimetype);
            return;
          }
          String cookie = CookieManager.getInstance().getCookie(url);
          fileExecutor.execute(
              () -> bridge.downloadHttp(url, userAgent, cookie, filename, mimetype));
        });
  }

  /**
   * Prefers the filename captured from the triggering {@code <a download>} click — the
   * DownloadListener callback isn't passed it, and for blob: URLs {@link URLUtil#guessFileName}
   * falls back to the blob URL's UUID.
   */
  private String resolveFilename(String url, String contentDisposition, String mimetype) {
    String pending = bridge.consumePendingDownloadFilename();
    if (pending != null && !pending.isEmpty()) {
      return pending;
    }
    return URLUtil.guessFileName(url, contentDisposition, mimetype);
  }

  /**
   * blob:/data: URLs only exist in the renderer's memory, so they can't be fetched from native code
   * directly. Fetch and base64-encode the content in JS, then hand it to the native bridge to write
   * out — the same MediaStore-backed path used for http(s) downloads.
   */
  private void saveBlobDownload(String url, String filename, String mimetype) {
    String quotedFilename = JSONObject.quote(filename);
    String script =
        "fetch("
            + JSONObject.quote(url)
            + ").then(function(r) { return r.blob(); }).then(function(blob) {"
            + "var reader = new FileReader();"
            + "reader.onload = function() {"
            + "var result = reader.result;"
            + "var base64 = result.substring(result.indexOf(',') + 1);"
            + "Kolibri.saveBlob(base64, "
            + quotedFilename
            + ", blob.type || "
            + JSONObject.quote(mimetype)
            + ");"
            + "};"
            + "reader.onerror = function() { Kolibri.notifyBlobDownloadFailed("
            + quotedFilename
            + "); };"
            + "reader.readAsDataURL(blob);"
            + "}).catch(function() { Kolibri.notifyBlobDownloadFailed("
            + quotedFilename
            + "); });";
    webView.evaluateJavascript(script, null);
  }

  private void loadKolibri() {
    Log.d(TAG, "Loading Kolibri");

    // Observe server readiness from singleton
    // Note: Using getInstance() not ViewModelProvider to ensure we observe
    // the same instance that Python updates via setServerReady()
    KolibriServerViewModel viewModel = KolibriServerViewModel.getInstance();

    viewModel
        .getServerReadyLiveData()
        .observe(
            this,
            ready -> {
              // A foregrounded page is left running; only onStop freezes it.
              if (!ready || currentServer != null) {
                return;
              }
              // Resume before loading — loadUrl on a paused WebView is not reliable.
              resumeWebView();
              loadInitializeUrl();
            });
  }

  /** Builds the initialization URL on a background thread, because it calls Python. */
  private void loadInitializeUrl() {
    new Thread(
            () -> {
              // Reading the saved path hits SharedPreferences, so keep it off the UI thread too.
              String savedLocation = WebViewLocation.getLastPath(this);
              Log.d(TAG, "Server ready, restoring path: " + savedLocation);
              String url =
                  Python.getInstance()
                      .getModule("main")
                      .callAttr(
                          "get_initialize_url", WebViewLocation.withoutFragment(savedLocation))
                      .toString();
              runOnUiThread(() -> loadIfOriginChanged(url, savedLocation));
            })
        .start();
  }

  /**
   * Keeps the live page when the server came back on its old port: {@code url} is the initialize
   * URL on the new port, so an unchanged origin means the page is still good. A page that failed to
   * load is the WebView's error page, and is reloaded.
   *
   * @param restoreLocation the saved location whose fragment this load should put back, dropped
   *     along with the load when the live page is kept
   */
  @VisibleForTesting
  void loadIfOriginChanged(String url, String restoreLocation) {
    if (webView == null || currentServer != null) {
      return;
    }
    if (!mainFrameLoadFailed && WebViewLocation.isSameOrigin(webView.getUrl(), url)) {
      Log.d(TAG, "Server came back on the same origin; leaving the page in place");
      return;
    }
    shouldClearHistory = true;
    WebViewLocation.noteInitializeUrl(url);
    armRestore(url, restoreLocation);
    webView.loadUrl(url);
  }

  /**
   * vue-router 3.6 listens for hash changes only once its first route resolves, so a fragment put
   * back after load can be dropped; the post-load restore is for WebViews without document-start
   * scripts.
   */
  private void armRestore(String url, String restoreLocation) {
    disarmRestore();
    if (restoreLocation == null) {
      return;
    }
    if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
      pendingRestoreLocation = restoreLocation;
      return;
    }
    String origin = WebViewLocation.originOf(url);
    restoreScript =
        WebViewCompat.addDocumentStartJavaScript(
            webView,
            WebViewLocation.restoreScript(this, origin, restoreLocation),
            Collections.singleton(origin));
  }

  private void disarmRestore() {
    if (restoreScript != null) {
      restoreScript.remove();
      restoreScript = null;
    }
    pendingRestoreLocation = null;
  }

  void showRemote(DiscoveredServer server) {
    ServerSelection.selectRemote(this, server);
    currentServer = server;
    shouldClearHistory = true;
    disarmRestore();
    stopService(new Intent(this, KolibriServerService.class));
    resumeWebView();
    bridge.distrustPage();
    webView.loadUrl(server.getBaseUrl());
    updateServerChip();
  }

  void showLocal() {
    ServerSelection.selectLocal(this);
    if (currentServer != null) {
      showSplash();
      bridge.distrustPage();
      webView.loadUrl("about:blank");
    }
    currentServer = null;
    shouldClearHistory = true;
    disarmRestore();
    startLocalServer();
    updateServerChip();
  }

  private void reloadLocal() {
    startLocalServer();
    if (isLocalServerReady()) {
      loadInitializeUrl();
    }
  }

  private void startLocalServer() {
    startService(new Intent(this, KolibriServerService.class));
  }

  private static boolean isLocalServerReady() {
    return Boolean.TRUE.equals(
        KolibriServerViewModel.getInstance().getServerReadyLiveData().getValue());
  }

  /** The remote server the WebView shows, or {@code null} when it shows this device's. */
  @VisibleForTesting
  DiscoveredServer currentServer() {
    return currentServer;
  }

  private boolean loadsInApp(String host) {
    return isLocalServer(host) || isCurrentServer(host);
  }

  private static boolean isLocalServer(String host) {
    return LOOPBACK_IP.equals(host)
        || LOCALHOST.equals(host)
        || WebViewLocation.isServedHost(host);
  }

  private boolean isCurrentServer(String host) {
    return currentServer != null && currentServer.getIp().equals(host);
  }

  private void trustCommittedPage(String url) {
    String host = Uri.parse(url).getHost();
    if (currentServer == null && isLocalServer(host)) {
      bridge.trustLocalPage();
    } else if (isCurrentServer(host)) {
      bridge.trustRemotePage(currentServer.getDeviceName());
    } else {
      bridge.distrustPage();
    }
  }

  private void setupServerChip() {
    serverStrip = findViewById(R.id.server_strip);
    serverChip = findViewById(R.id.server_chip);
    serverChip.setOnClickListener(v -> openServerSheet());
    updateServerChip();
    serverSheet = new ServerSheet(this, R.string.server_local, true, serverSheetListener);
  }

  private void updateServerChip() {
    String name =
        currentServer == null ? getString(R.string.server_local) : currentServer.getDeviceName();
    serverChip.setText(name);
    serverChip.setContentDescription(getString(R.string.server_chip_description, name));
    updateServerStrip();
  }

  private void updateServerStrip() {
    boolean somethingToPick = currentServer != null || !nearbyServers.isEmpty();
    boolean pageShown = splashContainer.getVisibility() != View.VISIBLE;
    serverStrip.setVisibility(pageShown && somethingToPick ? View.VISIBLE : View.GONE);
  }

  private void onNearbyServersChanged(List<DiscoveredServer> found) {
    if (isDestroyed()) {
      return;
    }
    nearbyServers = found;
    updateServerStrip();
    if (!discovering) {
      forEachSheet(sheet -> sheet.setServers(found));
    }
  }

  private void forEachSheet(Consumer<ServerSheet> update) {
    update.accept(serverSheet);
    if (launchSheet != null) {
      update.accept(launchSheet);
    }
  }

  private void openServerSheet() {
    discoverServers();
    serverSheet.show(ServerSelection.get(this));
  }

  private void discoverServers() {
    forEachSheet(ServerSheet::setSearching);
    if (discovering) {
      return;
    }
    discovering = true;
    String awaitedInstanceId = routeWhenFound ? ServerSelection.get(this) : null;
    ServerDiscovery.getInstance(this)
        .discover(awaitedInstanceId, found -> runOnUiThread(() -> onServersDiscovered(found)));
  }

  private void onServersDiscovered(@Nullable List<DiscoveredServer> found) {
    if (isDestroyed()) {
      return;
    }
    discovering = false;
    List<DiscoveredServer> listed = withNearbyServers(found);
    forEachSheet(sheet -> sheet.showFound(listed));
    if (routeWhenFound) {
      routeWhenFound = false;
      Runnable launchRoute = () -> routeLaunch(found);
      if (getLifecycle().getCurrentState().isAtLeast(Lifecycle.State.STARTED)) {
        launchRoute.run();
      } else {
        pendingLaunchRoute = launchRoute;
      }
    }
  }

  @Nullable
  private List<DiscoveredServer> withNearbyServers(@Nullable List<DiscoveredServer> found) {
    if (found == null) {
      return null;
    }
    Map<String, DiscoveredServer> byInstance = new LinkedHashMap<>();
    for (DiscoveredServer server : found) {
      byInstance.put(server.getInstanceId(), server);
    }
    for (DiscoveredServer server : nearbyServers) {
      byInstance.putIfAbsent(server.getInstanceId(), server);
    }
    return new ArrayList<>(byInstance.values());
  }

  private void routeLaunch(@Nullable List<DiscoveredServer> found) {
    if (found == null && ServerSelection.get(this) == null) {
      showSearchFailed();
    } else {
      route(found == null ? Collections.emptyList() : found);
    }
  }

  private void discoverAtLaunch() {
    routeWhenFound = true;
    discoverServers();
  }

  private void route(List<DiscoveredServer> found) {
    LaunchRoute route = LaunchRoute.of(ServerSelection.get(this), found);
    switch (route.getKind()) {
      case LOCAL:
        showLocal();
        break;
      case REMOTE:
        showRemote(route.getServer());
        break;
      case PICK:
        showLaunchSheet(R.string.start_my_own_kolibri, route.getServers());
        break;
      case UNREACHABLE:
        showUnreachable(found);
        break;
    }
  }

  private void showLaunchSheet(@StringRes int localLabel, List<DiscoveredServer> servers) {
    launchSheet = new ServerSheet(this, localLabel, false, serverSheetListener);
    launchSheet.setServers(servers);
    launchSheet.show(null);
  }

  private void showUnreachable(List<DiscoveredServer> found) {
    new MaterialAlertDialogBuilder(this)
        .setMessage(getString(R.string.server_unreachable, ServerSelection.getRemoteName(this)))
        .setCancelable(false)
        .setPositiveButton(R.string.server_unreachable_try_again, (d, w) -> discoverAtLaunch())
        .setNeutralButton(
            R.string.server_unreachable_choose_another,
            (d, w) -> showLaunchSheet(R.string.server_local, withNearbyServers(found)))
        .setNegativeButton(R.string.server_unreachable_use_local, (d, w) -> showLocal())
        .show();
  }

  private void showSearchFailed() {
    new MaterialAlertDialogBuilder(this)
        .setMessage(R.string.server_search_failed)
        .setCancelable(false)
        .setPositiveButton(R.string.server_unreachable_try_again, (d, w) -> discoverAtLaunch())
        .setNegativeButton(R.string.start_my_own_kolibri, (d, w) -> showLocal())
        .show();
  }

  private void showSplash() {
    splashContainer.setVisibility(View.VISIBLE);
    updateServerStrip();
  }

  /** Hide the splash screen */
  private void hideSplash() {
    if (splashContainer != null && splashContainer.getVisibility() == View.VISIBLE) {
      splashContainer.setVisibility(View.GONE);
    }
    updateServerStrip();
  }

  @Override
  protected void onDestroy() {
    super.onDestroy();
    forEachSheet(ServerSheet::dismiss);

    // Destroy WebView
    if (webView != null) {
      webView.destroy();
      webView = null;
    }
    fileExecutor.shutdown();
  }
}
