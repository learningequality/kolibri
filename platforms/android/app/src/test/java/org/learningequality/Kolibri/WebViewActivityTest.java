package org.learningequality.Kolibri;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNotSame;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.robolectric.Shadows.shadowOf;

import android.app.Application;
import android.app.Dialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.print.PageRange;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.WebHistoryItem;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.TextView;
import androidx.appcompat.app.AlertDialog;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.webkit.ScriptHandler;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import java.util.Arrays;
import java.util.Collections;
import java.util.Map;
import java.util.Set;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.learningequality.Kolibri.discovery.DiscoveredServer;
import org.learningequality.Kolibri.discovery.DiscoveredServers;
import org.learningequality.Kolibri.discovery.FakeServerDiscovery;
import org.learningequality.Kolibri.discovery.ServerDiscovery;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.shadows.ShadowDialog;
import org.robolectric.shadows.ShadowToast;
import org.robolectric.shadows.ShadowWebView;
import org.robolectric.util.ReflectionHelpers;
import org.robolectric.util.ReflectionHelpers.ClassParameter;

/**
 * {@code loadIfOriginChanged} is the seam — the observer reaches it through Chaquopy, which has no
 * JVM implementation, so the tests call it with the URL Python would have returned.
 */
@RunWith(RobolectricTestRunner.class)
@Config(
    shadows = {
      WebViewActivityTest.FreezeTrackingWebView.class,
      WebViewActivityAgeSignalsTest.FakeAgeSignalsManagerFactory.class,
      WebViewActivityTest.DocumentStartWebViewFeature.class,
      WebViewActivityTest.DocumentStartWebViewCompat.class
    },
    instrumentedPackages = "androidx.webkit")
public class WebViewActivityTest {
  private static final String ORIGIN = "http://127.0.0.1:46655";
  private static final String PAGE_PATH = "/en/facility/#/data/import";
  private static final String PAGE_URL = ORIGIN + PAGE_PATH;

  /** PAGE_PATH's page as the server serves it: {@code next} carries only the path. */
  private static final String FACILITY_PATH = "/en/facility/";

  static final String FACILITY_URL = ORIGIN + FACILITY_PATH;
  private static final String AUTH_PATH = "/en/auth/#/signin";
  private static final String AUTH_URL = ORIGIN + AUTH_PATH;
  private static final String DEVICE_PATH = "/en/device/";
  private static final String DEVICE_URL = ORIGIN + DEVICE_PATH;
  private static final String RESTORE_GUARD = "if (location.href !== ";
  private static final String SAME_ORIGIN_INITIALIZE_URL =
      ORIGIN + "/api/device/initialize/abc?auth_token=t";
  private static final String NEW_ORIGIN_INITIALIZE_URL =
      "http://127.0.0.1:45791/api/device/initialize/abc?auth_token=t";
  private static final String LAN_ORIGIN = "http://192.168.1.5:46655";
  private static final String LAN_INITIALIZE_URL =
      LAN_ORIGIN + "/api/device/initialize/abc?auth_token=t";

  private static final DiscoveredServer LIBRARY =
      DiscoveredServers.server("abc", "Library", "192.168.1.20");
  private static final String LIBRARY_ORIGIN = "http://192.168.1.20:" + DiscoveredServers.PORT;
  private static final DiscoveredServer LAB =
      DiscoveredServers.server("def", "Lab", "192.168.1.30");
  private static final DiscoveredServer OFFICE =
      DiscoveredServers.server("ghi", "Office", "192.168.1.40");

  private static final String DOWNLOAD_NAME = "report.csv";
  private static final String BLOB_DATA = "YSxiLGM=";

  private static final int[] DIALOG_BUTTONS = {
    DialogInterface.BUTTON_POSITIVE, DialogInterface.BUTTON_NEGATIVE, DialogInterface.BUTTON_NEUTRAL
  };

  private FakeServerDiscovery discovery;
  private ActivityController<WebViewActivity> controller;
  private WebView webView;
  private FreezeTrackingWebView shadowWebView;

  @Before
  public void setUp() {
    ServerSelection.selectLocal(application());
    launch();
    WebViewLocation.noteInitializeUrl(SAME_ORIGIN_INITIALIZE_URL);
  }

  @After
  public void tearDown() {
    controller.close();
    DocumentStartWebViewFeature.supported = false;
    DocumentStartWebViewCompat.script = null;
    ServerDiscovery.setInstanceForTesting(null);
    // The singleton is shared across test methods in a Robolectric sandbox, and it posts its
    // value, so the reset only lands once the main looper runs.
    KolibriServerViewModel.getInstance().resetServerState();
    shadowOf(Looper.getMainLooper()).idle();
  }

  @Test
  public void theFirstPageLeavesBackToTheSystem() {
    serverComesUp();
    reachAPage(PAGE_URL);

    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void backWalksHashHistoryAndThenLeavesBackToTheSystem() {
    serverComesUp();
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);
    visitRoute(PAGE_URL);
    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());

    controller.get().getOnBackPressedDispatcher().onBackPressed();

    assertEquals(FACILITY_URL, webView.getUrl());
    webView.getWebViewClient().doUpdateVisitedHistory(webView, FACILITY_URL, false);
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());

    visitRoute(PAGE_URL);

    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
    controller.get().getOnBackPressedDispatcher().onBackPressed();
    assertEquals(FACILITY_URL, webView.getUrl());
  }

  @Test
  public void historyNavigationStillWorksAfterReturningFromTheBackground() {
    serverComesUp();
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());

    controller.pause().stop().start().resume();
    visitRoute(PAGE_URL);

    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
    controller.get().getOnBackPressedDispatcher().onBackPressed();
    assertEquals(FACILITY_URL, webView.getUrl());
  }

  @Test
  public void pageFinishedEnablesBackWhenHistoryArrivesAfterTheVisitedHistoryCallback() {
    serverComesUp();
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);
    WebViewClient client = webView.getWebViewClient();
    client.doUpdateVisitedHistory(webView, PAGE_URL, false);
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
    shadowWebView.pushEntryToHistory(PAGE_URL);

    client.onPageFinished(webView, PAGE_URL);

    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
    controller.get().getOnBackPressedDispatcher().onBackPressed();
    assertEquals(FACILITY_URL, webView.getUrl());
  }

  @Test
  public void aNewOriginClearsBackHistory() {
    serverComesUp();
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);
    visitRoute(PAGE_URL);
    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());

    controller.get().loadIfOriginChanged(NEW_ORIGIN_INITIALIZE_URL, PAGE_PATH);
    reachAPage("http://127.0.0.1:45791" + PAGE_PATH);

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void switchingToAnotherServerClearsBackHistory() {
    showLibraryPage();
    visitRoute(LIBRARY_ORIGIN + FACILITY_PATH);
    visitRoute(LIBRARY_ORIGIN + PAGE_PATH);
    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());

    controller.get().showRemote(LAB);
    reachAPage(LAB.getBaseUrl());

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void switchingBackToLocalClearsBackHistory() {
    showLibraryPage();
    visitRoute(LIBRARY_ORIGIN + FACILITY_PATH);
    visitRoute(LIBRARY_ORIGIN + PAGE_PATH);
    assertTrue(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());

    controller.get().showLocal();
    reachAPage(PAGE_URL);

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void systemBarsAndCutoutKeepThePageAndSplashClear() {
    View root = controller.get().findViewById(R.id.root_container);
    WindowInsetsCompat insets =
        new WindowInsetsCompat.Builder()
            .setInsets(WindowInsetsCompat.Type.statusBars(), Insets.of(0, 63, 0, 0))
            .setInsets(WindowInsetsCompat.Type.navigationBars(), Insets.of(0, 0, 0, 48))
            .setInsets(WindowInsetsCompat.Type.displayCutout(), Insets.of(80, 0, 0, 0))
            .build();

    ViewCompat.dispatchApplyWindowInsets(root, insets);

    assertEquals(80, root.getPaddingLeft());
    assertEquals(63, root.getPaddingTop());
    assertEquals(0, root.getPaddingRight());
    assertEquals(48, root.getPaddingBottom());
  }

  @Test
  public void theKeyboardKeepsThePageClearAndClosingItRestoresNavigationBarPadding() {
    View root = controller.get().findViewById(R.id.root_container);
    WindowInsetsCompat bars =
        new WindowInsetsCompat.Builder()
            .setInsets(WindowInsetsCompat.Type.navigationBars(), Insets.of(0, 0, 0, 48))
            .build();
    WindowInsetsCompat keyboard =
        new WindowInsetsCompat.Builder(bars)
            .setInsets(WindowInsetsCompat.Type.ime(), Insets.of(0, 0, 0, 900))
            .build();

    ViewCompat.dispatchApplyWindowInsets(root, keyboard);

    assertEquals(900, root.getPaddingBottom());

    ViewCompat.dispatchApplyWindowInsets(root, bars);

    assertEquals(48, root.getPaddingBottom());
  }

  @Test
  @Config(sdk = 26)
  public void aResizedAndroid8WindowDoesNotReserveTheKeyboardHeightAgain() {
    View root = controller.get().findViewById(R.id.root_container);
    assertTrue(root.isAttachedToWindow());
    Object attachInfo = ReflectionHelpers.getField(root, "mAttachInfo");
    Rect visibleInsets = ReflectionHelpers.getField(attachInfo, "mVisibleInsets");
    visibleInsets.set(0, 63, 0, 900);
    WindowInsets consumed =
        ReflectionHelpers.callConstructor(
                WindowInsets.class, ClassParameter.from(Rect.class, new Rect(0, 63, 0, 900)))
            .consumeSystemWindowInsets();
    WindowInsetsCompat insets = WindowInsetsCompat.toWindowInsetsCompat(consumed, root);
    assertEquals(900, insets.getInsets(WindowInsetsCompat.Type.ime()).bottom);
    assertEquals(0, insets.getInsets(WindowInsetsCompat.Type.systemBars()).bottom);

    root.dispatchApplyWindowInsets(consumed);

    assertEquals(0, root.getPaddingBottom());
  }

  @Test
  public void aPageSurvivesRotatingToATabletSizedWindow() {
    serverComesUp();
    reachAPage(PAGE_URL);
    WebViewActivity activity = controller.get();
    Configuration tablet = new Configuration(activity.getResources().getConfiguration());
    tablet.orientation = Configuration.ORIENTATION_LANDSCAPE;
    tablet.screenWidthDp = 1280;
    tablet.screenHeightDp = 800;
    tablet.smallestScreenWidthDp = 800;
    tablet.screenLayout =
        (tablet.screenLayout & ~Configuration.SCREENLAYOUT_SIZE_MASK)
            | Configuration.SCREENLAYOUT_SIZE_XLARGE;

    controller.configurationChange(tablet);

    assertSame(activity, controller.get());
    assertSame(webView, controller.get().findViewById(R.id.webview));
    assertEquals(PAGE_URL, webView.getUrl());
  }

  @Test
  public void aPageSurvivesTheServerBeingStoppedAndComingBackOnItsPort() {
    serverComesUp();
    // Cold start: no page to keep, so the initialize URL is loaded.
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, null);
    assertEquals(SAME_ORIGIN_INITIALIZE_URL, shadowWebView.getLastLoadedUrl());
    reachAPage(PAGE_URL);
    // That URL 302s to the page, so restoring it would nest a spent token in the next one.
    webView.getWebViewClient().doUpdateVisitedHistory(webView, SAME_ORIGIN_INITIALIZE_URL, false);
    assertEquals(PAGE_PATH, WebViewLocation.getLastPath(controller.get()));

    serverIsStoppedWhileTheAppIsAway();
    assertFrozen();

    // Back in the foreground before the server has restarted: nothing may be issued yet.
    controller.start();
    assertFrozen();

    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    assertRunning();
    assertEquals(PAGE_URL, shadowWebView.getLastLoadedUrl());
  }

  /** The common case — the idle stop fires at ~60s, so a shorter trip away leaves the server up. */
  @Test
  public void aPageWhoseServerNeverWentAwayIsThawedOnReturning() {
    serverComesUp();
    reachAPage(PAGE_URL);

    controller.stop().start();

    assertRunning();
    assertEquals(PAGE_URL, shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void aRestartThatCouldNotRebindThePortReloadsAtTheNewOrigin() {
    serverComesUp();
    reachAPage(PAGE_URL);

    serverIsStoppedWhileTheAppIsAway();
    controller.start();
    serverComesUp();
    controller.get().loadIfOriginChanged(NEW_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    assertEquals(NEW_ORIGIN_INITIALIZE_URL, shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void aPageThatDiedAgainstTheStoppedServerIsReloaded() {
    serverComesUp();
    reachAFailedPage();

    serverIsStoppedWhileTheAppIsAway();
    controller.start();
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    assertEquals(SAME_ORIGIN_INITIALIZE_URL, shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void theSavedFragmentIsPutBackOnThePageTheServerServed() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);
    reachAPage(FACILITY_URL);

    assertEquals(restoreScript(PAGE_URL), injectedRestore());
    assertEquals(PAGE_PATH, WebViewLocation.getLastPath(controller.get()));
  }

  /** Pins #15232. */
  @Test
  public void aSignedOutFragmentDoesNotFollowTheRedirectOntoTheNextPage() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, null);
    // Signing out leaves the WebView on the sign-in route.
    reachAPage(AUTH_URL);
    assertEquals(AUTH_PATH, WebViewLocation.getLastPath(controller.get()));

    relaunchAfterAForceClose();
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, AUTH_PATH);
    // The app key signed the user back in, so /en/auth/ 302'd to the page that role gets.
    reachAPage(DEVICE_URL);

    assertNull(injectedRestore());
    assertEquals(DEVICE_PATH, WebViewLocation.getLastPath(controller.get()));
  }

  @Test
  public void pagesOnASingleListenAddressStayInTheApp() {
    serverComesUp();
    controller.get().loadIfOriginChanged(LAN_INITIALIZE_URL, null);
    WebViewClient client = webView.getWebViewClient();

    assertFalse(client.shouldOverrideUrlLoading(webView, requestFor(LAN_ORIGIN + DEVICE_PATH)));
    assertTrue(
        client.shouldOverrideUrlLoading(webView, requestFor("https://learningequality.org/")));
  }

  @Test
  public void theReloadARestoreTriggersClearsBackHistory() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);

    // WebView 66 keeps the replaced entry, so the reload lands on a second one.
    visitRoute(PAGE_URL);
    reachAPage(PAGE_URL);

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void theRestoreReloadClearsBackHistoryAfterTheReplaceReportsAFinishedPage() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);

    // WebView reports the same-document location.replace with onPageFinished alone.
    visitRoute(PAGE_URL);
    webView.getWebViewClient().onPageFinished(webView, PAGE_URL);
    visitRoute(PAGE_URL);
    reachAPage(PAGE_URL);

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void switchingServersClearsBackHistoryAfterTheOldPageReportsAFinishedRoute() {
    showLibraryPage();
    visitRoute(LIBRARY_ORIGIN + FACILITY_PATH);

    controller.get().showRemote(LAB);
    visitRoute(LIBRARY_ORIGIN + PAGE_PATH);
    webView.getWebViewClient().onPageFinished(webView, LIBRARY_ORIGIN + PAGE_PATH);
    visitRoute(LAB.getBaseUrl());
    reachAPage(LAB.getBaseUrl());

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void switchingServersClearsBackHistoryAfterTheOldPageFinishesARouteOnceTheLoadStarted() {
    showLibraryPage();
    visitRoute(LIBRARY_ORIGIN + FACILITY_PATH);

    controller.get().showRemote(LAB);
    // WebView 66 calls onPageStarted when a navigation starts, before it commits.
    webView.getWebViewClient().onPageStarted(webView, LAB.getBaseUrl(), null);
    visitRoute(LIBRARY_ORIGIN + PAGE_PATH);
    webView.getWebViewClient().onPageFinished(webView, LIBRARY_ORIGIN + PAGE_PATH);
    visitRoute(LAB.getBaseUrl());
    reachAPage(LAB.getBaseUrl());

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void switchingServersClearsBackHistoryWhenTheLoadStartsTwice() {
    showLibraryPage();
    visitRoute(LIBRARY_ORIGIN + FACILITY_PATH);
    visitRoute(LIBRARY_ORIGIN + PAGE_PATH);

    controller.get().showRemote(LAB);
    webView.getWebViewClient().onPageStarted(webView, LAB.getBaseUrl(), null);
    reachAPage(LAB.getBaseUrl());

    assertFalse(webView.canGoBack());
    assertFalse(controller.get().getOnBackPressedDispatcher().hasEnabledCallbacks());
  }

  @Test
  public void aRestoreTheRouterAlreadyReachedKeepsLaterBackHistory() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);
    reachAPage(FACILITY_URL);
    visitRoute(FACILITY_URL);
    shadowWebView.getLastEvaluatedJavascriptCallback().onReceiveValue("false");

    visitRoute(PAGE_URL);
    reachAPage(DEVICE_URL);

    assertTrue(webView.canGoBack());
  }

  /** A restore that outlives its load would yank a later navigation back to the fragment. */
  @Test
  public void aRestoreIsSpentOnTheLoadThatArmedIt() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);
    reachAPage(FACILITY_URL);

    // Each plugin is its own document, so reaching the saved page later is a full load.
    reachAPage(FACILITY_URL);

    assertNull(injectedRestore());
    assertEquals(FACILITY_PATH, WebViewLocation.getLastPath(controller.get()));
  }

  @Test
  public void theSavedLocationIsRestoredAtDocumentStartOnTheServedOrigin() {
    DocumentStartWebViewFeature.supported = true;
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    assertTrue(DocumentStartWebViewCompat.script.contains(JSONObject.quote(PAGE_PATH)));
    assertTrue(DocumentStartWebViewCompat.script.contains(JSONObject.quote(ORIGIN)));
    assertEquals(Collections.singleton(ORIGIN), DocumentStartWebViewCompat.origins);

    reachAPage(FACILITY_URL);

    assertNull(injectedRestore());
    assertNull(DocumentStartWebViewCompat.script);
  }

  @Test
  public void aRemoteServerLoadsAtItsBaseUrlWithNoToken() {
    Map<String, String> txt = DiscoveredServers.kolibriTxt("abc", "Library");
    txt.put("prefix", "\"/kolibri/\"");
    DiscoveredServer prefixed =
        DiscoveredServer.fromTxt(txt, "192.168.1.20", DiscoveredServers.PORT);

    controller.get().showRemote(prefixed);

    assertEquals(LIBRARY_ORIGIN + "/kolibri/", shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void showingARemoteServerStopsTheLocalOne() {
    controller.get().showRemote(LIBRARY);

    assertServerService(shadowOf(application()).getNextStoppedService());
  }

  @Test
  public void aRemoteChoiceIsRemembered() {
    controller.get().showRemote(LIBRARY);

    assertEquals(LIBRARY, controller.get().currentServer());
    assertEquals("abc", ServerSelection.get(application()));
  }

  @Test
  public void aRemoteSelectionStartsNoLocalServerOnReturning() {
    controller.get().showRemote(LIBRARY);
    controller.stop();
    shadowOf(application()).clearStartedServices();

    controller.start();

    assertNull(shadowOf(application()).getNextStartedService());
  }

  @Test
  public void aLocalSelectionRestartsTheServerOnReturning() {
    ServerSelection.selectLocal(application());
    controller.stop();
    shadowOf(application()).clearStartedServices();

    controller.start();

    assertServerService(shadowOf(application()).getNextStartedService());
  }

  @Test
  public void aRemotePageIsThawedOnReturning() {
    controller.get().showRemote(LIBRARY);
    reachAPage(LIBRARY_ORIGIN + FACILITY_PATH);

    controller.stop().start();

    assertRunning();
  }

  @Test
  public void theSelectedServerStaysInAppOnAnyOfItsPorts() {
    controller.get().showRemote(LIBRARY);

    assertTrue(staysInApp(LIBRARY_ORIGIN + FACILITY_PATH));
    assertTrue(staysInApp("http://192.168.1.20:8081/zipcontent/a.zip/index.html"));
  }

  @Test
  public void loopbackStaysInAppWhileRemote() {
    controller.get().showRemote(LIBRARY);

    assertTrue(staysInApp(PAGE_URL));
  }

  @Test
  public void anUnselectedHostOpensInTheBrowserWhileRemote() {
    controller.get().showRemote(LIBRARY);

    assertOpensInTheBrowser(LAB.getBaseUrl());
    assertOpensInTheBrowser("https://learningequality.org/");
  }

  @Test
  public void switchingBackToLocalStartsTheServer() {
    controller.get().showRemote(LIBRARY);
    shadowOf(application()).clearStartedServices();

    controller.get().showLocal();

    assertServerService(shadowOf(application()).getNextStartedService());
    assertNull(controller.get().currentServer());
    assertEquals(ServerSelection.LOCAL, ServerSelection.get(application()));
  }

  @Test
  public void switchingBackToLocalSendsTheOldRemoteToTheBrowser() {
    controller.get().showRemote(LIBRARY);

    controller.get().showLocal();

    assertOpensInTheBrowser(LIBRARY.getBaseUrl());
  }

  @Test
  public void switchingBackToLocalCoversTheRemotePageUntilTheLocalOneLoads() {
    controller.get().showRemote(LIBRARY);
    reachAPage(LIBRARY_ORIGIN + FACILITY_PATH);

    controller.get().showLocal();
    reachAPage(LIBRARY_ORIGIN + PAGE_PATH);

    assertCovered();

    reachAPage(PAGE_URL);

    assertUncovered();
  }

  @Test
  public void switchingBackToLocalUnloadsTheRemotePage() {
    controller.get().showRemote(LIBRARY);
    reachAPage(LIBRARY_ORIGIN + FACILITY_PATH);

    controller.get().showLocal();

    assertEquals("about:blank", shadowWebView.getLastLoadedUrl());

    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    assertEquals(SAME_ORIGIN_INITIALIZE_URL, shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void choosingLocalWhileAlreadyLocalLeavesThePageUncovered() {
    serverComesUp();
    reachAPage(PAGE_URL);

    controller.get().showLocal();

    assertUncovered();
  }

  @Test
  public void theServerChipSitsBelowThePageRatherThanOverIt() {
    serverComesUp();
    reachAPage(PAGE_URL);
    discovery.nearby(LIBRARY);
    View root = controller.get().findViewById(R.id.root_container);
    root.measure(
        View.MeasureSpec.makeMeasureSpec(360, View.MeasureSpec.EXACTLY),
        View.MeasureSpec.makeMeasureSpec(640, View.MeasureSpec.EXACTLY));
    root.layout(0, 0, 360, 640);
    View chip = controller.get().findViewById(R.id.server_chip);

    assertTrue("chip is laid out", chip.getHeight() > 0);
    assertTrue(
        "chip is below the page",
        topInWindow(chip) >= topInWindow(webView) + webView.getHeight());
  }

  @Test
  public void aLocalLoadLandingAfterSwitchingToARemoteIsDropped() {
    controller.get().showRemote(LIBRARY);

    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    assertEquals(LIBRARY.getBaseUrl(), shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void remoteNavigationsLeaveTheSavedLocalPathAlone() {
    serverComesUp();
    reachAPage(PAGE_URL);

    controller.get().showRemote(LIBRARY);
    reachAPage(LIBRARY_ORIGIN + FACILITY_PATH);
    webView.getWebViewClient().doUpdateVisitedHistory(webView, LIBRARY_ORIGIN + PAGE_PATH, false);

    assertEquals(PAGE_PATH, WebViewLocation.getLastPath(controller.get()));
  }

  @Test
  public void aPendingLocalRestoreIsNotPutOnARemotePage() {
    serverComesUp();
    controller.get().loadIfOriginChanged(SAME_ORIGIN_INITIALIZE_URL, PAGE_PATH);

    controller.get().showRemote(LIBRARY);
    reachAPage(LIBRARY_ORIGIN + FACILITY_PATH);

    assertNull(injectedRestore());
  }

  @Test
  public void aFirstRunWithSeveralServersNearbyOffersThemAndThisDevice() {
    relaunchWithNothingChosen();

    discovery.answer(LIBRARY, LAB);

    Dialog picker = ServerSheetTest.sheet();
    assertTrue(picker.isShowing());
    assertFalse(shadowOf(picker).isCancelable());
    assertEquals(
        Arrays.asList(application().getString(R.string.start_my_own_kolibri), "Library", "Lab"),
        ServerSheetTest.rowNames());
    assertNull(shadowWebView.getLastLoadedUrl());
    assertNull(shadowOf(application()).getNextStartedService());
  }

  @Test
  public void aFirstRunPickerCannotBeDraggedDown() {
    relaunchWithNothingChosen();

    discovery.answer(LIBRARY, LAB);

    assertFalse(ServerSheetTest.sheetBehavior().isDraggable());
  }

  @Test
  public void aFirstRunPickerFollowsServersTurningUpAndLeaving() {
    relaunchWithNothingChosen();
    discovery.answer(LIBRARY, LAB);

    discovery.nearby(LIBRARY, OFFICE);

    assertEquals(
        Arrays.asList(application().getString(R.string.start_my_own_kolibri), "Library", "Office"),
        ServerSheetTest.rowNames());
  }

  @Test
  public void aFirstRunWithOneServerNearbyOpensIt() {
    relaunchWithNothingChosen();

    discovery.answer(LIBRARY);

    assertEquals(LIBRARY.getBaseUrl(), shadowWebView.getLastLoadedUrl());
    assertEquals("abc", ServerSelection.get(application()));
    assertNull(ShadowDialog.getLatestDialog());
  }

  @Test
  public void aFirstRunWithNoServerNearbyStartsItsOwn() {
    relaunchWithNothingChosen();
    assertNull(shadowOf(application()).getNextStartedService());

    discovery.answer();

    assertServerService(shadowOf(application()).getNextStartedService());
    assertEquals(ServerSelection.LOCAL, ServerSelection.get(application()));
  }

  @Test
  public void aLocalSelectionStartsTheServerWithoutWaitingForDiscovery() {
    assertServerService(shadowOf(application()).getNextStartedService());
    assertEquals(0, discovery.calls());
  }

  @Test
  public void nearbyServersAreWatchedForOnlyWhileTheAppIsInTheForeground() {
    assertTrue(discovery.watching());

    controller.stop();

    assertFalse(discovery.watching());

    controller.start();

    assertTrue(discovery.watching());
  }

  @Test
  public void aRemotePagePrintsOnlyOnceTheUserAllowsIt() {
    showLibraryPage();

    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();

    TextView message = latestAlertDialog().findViewById(android.R.id.message);
    assertEquals(
        application().getString(R.string.remote_print_confirm, "Library"),
        message.getText().toString());
    assertEquals(0, shadowWebView.printAdapters);

    clickDialogButton(R.string.remote_print_allow);

    assertEquals(1, shadowWebView.printAdapters);
  }

  @Test
  public void aPageFromThisDevicesServerPrintsWithoutAsking() {
    serverComesUp();
    reachAPage(PAGE_URL);

    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();

    assertNull(ShadowDialog.getLatestDialog());
    assertEquals(1, shadowWebView.printAdapters);
  }

  @Test
  public void aRemotePageAsksOneQuestionAtATime() {
    showLibraryPage();
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();
    Dialog asked = ShadowDialog.getLatestDialog();

    bridge().print();
    startBlobDownload(LIBRARY_ORIGIN);
    shadowOf(Looper.getMainLooper()).idle();
    assertSame(asked, ShadowDialog.getLatestDialog());

    clickDialogButton(R.string.remote_print_allow);
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();
    assertNotSame(asked, ShadowDialog.getLatestDialog());
  }

  @Test
  public void aRemotePageTheUserCancelledAsksAgainOnItsNextPrint() {
    showLibraryPage();
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();
    Dialog asked = ShadowDialog.getLatestDialog();

    clickDialogButton(android.R.string.cancel);
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();

    assertNotSame(asked, ShadowDialog.getLatestDialog());
    assertTrue(ShadowDialog.getLatestDialog().isShowing());
    assertEquals(0, shadowWebView.printAdapters);
  }

  @Test
  public void aRemotePageDismissedWithBackAsksAgainOnItsNextDownload() {
    showLibraryPage();
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();
    Dialog asked = ShadowDialog.getLatestDialog();

    asked.cancel();
    shadowOf(Looper.getMainLooper()).idle();
    startBlobDownload(LIBRARY_ORIGIN);

    TextView message = latestAlertDialog().findViewById(android.R.id.message);
    assertEquals(
        application().getString(R.string.remote_download_confirm, DOWNLOAD_NAME, "Library"),
        message.getText().toString());
  }

  @Test
  public void aRemotePagesQuestionGoesWhenTheUserLeavesThatServer() {
    showLibraryPage();
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();
    Dialog asked = ShadowDialog.getLatestDialog();

    controller.get().showRemote(LAB);

    assertFalse(asked.isShowing());
  }

  @Test
  public void aRemoteDownloadStartsOnlyOnceTheUserAllowsIt() {
    showLibraryPage();

    startBlobDownload(LIBRARY_ORIGIN);

    TextView message = latestAlertDialog().findViewById(android.R.id.message);
    assertEquals(
        application().getString(R.string.remote_download_confirm, DOWNLOAD_NAME, "Library"),
        message.getText().toString());
    assertEquals(0, ShadowToast.shownToastCount());
    assertNull(blobFetch());

    clickDialogButton(R.string.remote_download_allow);

    assertNotNull(blobFetch());
    assertEquals(
        application().getString(R.string.toast_download_started, DOWNLOAD_NAME),
        ShadowToast.getTextOfLatestToast());
  }

  @Test
  public void aDownloadFromThisDevicesServerStartsWithoutAsking() {
    serverComesUp();
    reachAPage(PAGE_URL);

    startBlobDownload(ORIGIN);

    assertNull(ShadowDialog.getLatestDialog());
    assertNotNull(blobFetch());
  }

  @Test
  public void aRemotePageCannotSaveAFileTheUserDidNotAllow() {
    showLibraryPage();

    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");
    bridge().notifyBlobDownloadFailed(DOWNLOAD_NAME);

    assertEquals(0, ShadowToast.shownToastCount());
  }

  @Test
  public void aRemotePageSavesTheOneFileTheUserAllowed() {
    showLibraryPage();
    allowLibraryDownload();
    int toasts = ShadowToast.shownToastCount();

    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");

    assertEquals(toasts + 1, ShadowToast.shownToastCount());

    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");

    assertEquals(toasts + 1, ShadowToast.shownToastCount());
  }

  @Test
  public void aRemotePageSavesEachOfTwoDownloadsTheUserAllowed() {
    showLibraryPage();
    allowLibraryDownload();
    allowLibraryDownload();
    int toasts = ShadowToast.shownToastCount();

    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");
    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");

    assertEquals(toasts + 2, ShadowToast.shownToastCount());
  }

  @Test
  public void aRemotePageBeingLeftForThisDeviceCannotSaveAFile() {
    showLibraryPage();
    allowLibraryDownload();
    int toasts = ShadowToast.shownToastCount();

    controller.get().showLocal();
    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");

    assertEquals(toasts, ShadowToast.shownToastCount());
  }

  @Test
  public void aRemotePagesQuestionGoesWhenTheUserLeavesForThisDevice() {
    showLibraryPage();
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();
    Dialog asked = ShadowDialog.getLatestDialog();

    controller.get().showLocal();

    assertFalse(asked.isShowing());
  }

  @Test
  public void aRemotePageBeingLeftForAnotherCannotAskToPrint() {
    showLibraryPage();

    controller.get().showRemote(LAB);
    bridge().print();
    shadowOf(Looper.getMainLooper()).idle();

    assertNull(ShadowDialog.getLatestDialog());
  }

  @Test
  public void aPrintAskedForJustBeforeTheServerChangesIsNotAsked() throws InterruptedException {
    showLibraryPage();
    Thread javaBridge = new Thread(() -> bridge().print());
    javaBridge.start();
    javaBridge.join();

    controller.get().showRemote(LAB);
    shadowOf(Looper.getMainLooper()).idle();

    assertNull(ShadowDialog.getLatestDialog());
  }

  @Test
  public void aDownloadTheUserAllowedCannotBeSavedByTheNextServersPage() {
    showLibraryPage();
    allowLibraryDownload();
    int toasts = ShadowToast.shownToastCount();

    controller.get().showRemote(LAB);
    reachAPage(LAB.getBaseUrl());
    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");

    assertEquals(toasts, ShadowToast.shownToastCount());
  }

  @Test
  public void thisDevicesServerSavesFilesWithoutAsking() {
    serverComesUp();
    reachAPage(PAGE_URL);

    bridge().saveBlob(BLOB_DATA, DOWNLOAD_NAME, "text/csv");

    assertEquals(1, ShadowToast.shownToastCount());
  }

  @Test
  public void aLaunchSearchForARememberedServerEndsOnceItIsFound() {
    relaunchWithRemoteChosen(LIBRARY);

    assertEquals("abc", discovery.awaitedInstanceId());
  }

  @Test
  public void aSearchFromTheSheetWaitsForEveryServer() {
    relaunchWithRemoteChosen(LIBRARY);
    discovery.answer(LIBRARY);

    controller.get().findViewById(R.id.server_chip).performClick();

    assertEquals(2, discovery.calls());
    assertNull(discovery.awaitedInstanceId());
  }

  @Test
  public void aRememberedServerFoundAtANewAddressLoadsThere() {
    relaunchWithRemoteChosen(LIBRARY);

    discovery.answer(DiscoveredServers.server("abc", "Library", "192.168.1.99"));

    assertEquals(
        "http://192.168.1.99:" + DiscoveredServers.PORT + "/", shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void aLaunchSearchEndingWhileTheAppIsAwayLoadsTheServerOnReturning() {
    relaunchWithRemoteChosen(LIBRARY);
    controller.stop();

    discovery.answer(LIBRARY);

    assertNull(shadowWebView.getLastLoadedUrl());
    assertFrozen();

    controller.start();

    assertEquals(LIBRARY.getBaseUrl(), shadowWebView.getLastLoadedUrl());
    assertRunning();
  }

  @Test
  public void aFirstRunWhoseSearchCouldNotRunChoosesNothing() {
    relaunchWithNothingChosen();

    discovery.fail();

    AlertDialog dialog = latestAlertDialog();
    assertTrue(dialog.isShowing());
    assertFalse(shadowOf(dialog).isCancelable());
    TextView message = dialog.findViewById(android.R.id.message);
    assertEquals(
        application().getString(R.string.server_search_failed), message.getText().toString());
    assertNull(ServerSelection.get(application()));
    assertNull(shadowOf(application()).getNextStartedService());
  }

  @Test
  public void tryingAgainAfterAFirstRunSearchCouldNotRunOpensTheServerFound() {
    relaunchWithNothingChosen();
    discovery.fail();

    clickDialogButton(R.string.server_unreachable_try_again);
    assertEquals(2, discovery.calls());
    discovery.answer(LIBRARY);

    assertEquals(LIBRARY.getBaseUrl(), shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void startingItsOwnAfterAFirstRunSearchCouldNotRunStartsTheServer() {
    relaunchWithNothingChosen();
    discovery.fail();

    clickDialogButton(R.string.start_my_own_kolibri);

    assertServerService(shadowOf(application()).getNextStartedService());
    assertEquals(ServerSelection.LOCAL, ServerSelection.get(application()));
  }

  @Test
  public void aRememberedServerWhoseSearchCouldNotRunIsUnreachable() {
    relaunchWithRemoteChosen(LIBRARY);

    discovery.fail();

    TextView message = latestAlertDialog().findViewById(android.R.id.message);
    assertEquals(
        application().getString(R.string.server_unreachable, "Library"),
        message.getText().toString());
    assertEquals("abc", ServerSelection.get(application()));
  }

  @Test
  public void aMissingRememberedServerIsNamedInTheDialog() {
    relaunchWithRemoteChosen(LIBRARY);

    discovery.answer(LAB);

    AlertDialog dialog = latestAlertDialog();
    assertTrue(dialog.isShowing());
    assertFalse(shadowOf(dialog).isCancelable());
    TextView message = dialog.findViewById(android.R.id.message);
    assertEquals(
        application().getString(R.string.server_unreachable, "Library"),
        message.getText().toString());
    assertNull(shadowWebView.getLastLoadedUrl());
    assertNull(shadowOf(application()).getNextStartedService());
  }

  @Test
  public void tryingAgainForAMissingServerSearchesAgainAndLoadsItOnceFound() {
    relaunchWithRemoteChosen(LIBRARY);
    discovery.answer(LAB);

    clickDialogButton(R.string.server_unreachable_try_again);
    assertEquals(2, discovery.calls());
    discovery.answer(LIBRARY);

    assertEquals(LIBRARY.getBaseUrl(), shadowWebView.getLastLoadedUrl());
  }

  @Test
  public void choosingAnotherServerForAMissingOneListsWhatWasFound() {
    relaunchWithRemoteChosen(LIBRARY);
    discovery.answer(LAB);

    clickDialogButton(R.string.server_unreachable_choose_another);

    assertTrue(ServerSheetTest.sheet().isShowing());
    assertEquals(
        Arrays.asList(application().getString(R.string.server_local), "Lab"),
        ServerSheetTest.rowNames());
  }

  @Test
  public void choosingAnotherServerForAMissingOneListsServersFoundSince() {
    relaunchWithRemoteChosen(LIBRARY);
    discovery.answer(LAB);
    discovery.nearby(LAB, OFFICE);

    clickDialogButton(R.string.server_unreachable_choose_another);

    assertEquals(
        Arrays.asList(application().getString(R.string.server_local), "Lab", "Office"),
        ServerSheetTest.rowNames());
  }

  @Test
  public void usingThisDeviceForAMissingServerSwitchesToIt() {
    relaunchWithRemoteChosen(LIBRARY);
    discovery.answer();

    clickDialogButton(R.string.server_unreachable_use_local);

    assertServerService(shadowOf(application()).getNextStartedService());
    assertEquals(ServerSelection.LOCAL, ServerSelection.get(application()));
  }

  @Test
  public void aLaunchSearchEndingAfterTheActivityIsGoneDoesNothing() {
    relaunchWithNothingChosen();
    controller.close();

    discovery.answer(LIBRARY);

    assertNull(ServerSelection.get(application()));
  }

  private static Application application() {
    return RuntimeEnvironment.getApplication();
  }

  private void launch() {
    discovery = new FakeServerDiscovery();
    ServerDiscovery.setInstanceForTesting(discovery);
    controller = Robolectric.buildActivity(WebViewActivity.class).setup();
    webView = controller.get().findViewById(R.id.webview);
    shadowWebView = (FreezeTrackingWebView) shadowOf(webView);
  }

  private void relaunchWithNothingChosen() {
    relaunchAfter(
        () ->
            application()
                .getSharedPreferences("kolibri_server", Context.MODE_PRIVATE)
                .edit()
                .clear()
                .commit());
  }

  private void relaunchWithRemoteChosen(DiscoveredServer server) {
    relaunchAfter(() -> ServerSelection.selectRemote(application(), server));
  }

  private void relaunchAfter(Runnable choose) {
    controller.close();
    choose.run();
    shadowOf(application()).clearStartedServices();
    launch();
  }

  private KolibriJavascriptBridge bridge() {
    return (KolibriJavascriptBridge) shadowWebView.getJavascriptInterface("Kolibri");
  }

  private void showLibraryPage() {
    controller.get().showRemote(LIBRARY);
    reachAPage(LIBRARY_ORIGIN + FACILITY_PATH);
  }

  private void allowLibraryDownload() {
    startBlobDownload(LIBRARY_ORIGIN);
    clickDialogButton(R.string.remote_download_allow);
  }

  private void startBlobDownload(String origin) {
    shadowWebView
        .getDownloadListener()
        .onDownloadStart(
            "blob:" + origin + "/0b5c1a52",
            "Mozilla/5.0",
            "attachment; filename=" + DOWNLOAD_NAME,
            "text/csv",
            3);
    shadowOf(Looper.getMainLooper()).idle();
  }

  /** The script fetching a blob download, or {@code null} when none was injected. */
  private String blobFetch() {
    String script = shadowWebView.getLastEvaluatedJavascript();
    return script != null && script.startsWith("fetch(") ? script : null;
  }

  private static AlertDialog latestAlertDialog() {
    return (AlertDialog) ShadowDialog.getLatestDialog();
  }

  private static void clickDialogButton(int label) {
    AlertDialog dialog = latestAlertDialog();
    String text = application().getString(label);
    for (int which : DIALOG_BUTTONS) {
      Button button = dialog.getButton(which);
      if (button != null && text.contentEquals(button.getText())) {
        ServerSheetTest.click(button);
        return;
      }
    }
    throw new AssertionError("No button labelled " + text);
  }

  static void assertServerService(Intent intent) {
    assertNotNull(intent);
    assertEquals(KolibriServerService.class.getName(), intent.getComponent().getClassName());
  }

  private boolean staysInApp(String url) {
    WebResourceRequest request = mock(WebResourceRequest.class);
    when(request.getUrl()).thenReturn(Uri.parse(url));
    return !webView.getWebViewClient().shouldOverrideUrlLoading(webView, request);
  }

  private void assertOpensInTheBrowser(String url) {
    assertFalse(staysInApp(url));
    Intent intent = shadowOf(controller.get()).getNextStartedActivity();
    assertNotNull(intent);
    assertEquals(Intent.ACTION_VIEW, intent.getAction());
    assertEquals(Uri.parse(url), intent.getData());
  }

  /** The restore the last finished load injected, or {@code null} when it injected none. */
  private String injectedRestore() {
    String script = shadowWebView.getLastEvaluatedJavascript();
    return script != null && script.startsWith(RESTORE_GUARD) ? script : null;
  }

  /** The script a restore to {@code url} injects, guard and all. */
  private static String restoreScript(String url) {
    String quoted = JSONObject.quote(url);
    return RESTORE_GUARD
        + quoted
        + ") { location.replace("
        + quoted
        + "); location.reload(); } else { false }";
  }

  private void assertCovered() {
    assertEquals(
        View.VISIBLE, controller.get().findViewById(R.id.splash_container).getVisibility());
    assertEquals(View.GONE, controller.get().findViewById(R.id.server_strip).getVisibility());
  }

  private void assertUncovered() {
    assertEquals(View.GONE, controller.get().findViewById(R.id.splash_container).getVisibility());
  }

  private static int topInWindow(View view) {
    int[] location = new int[2];
    view.getLocationInWindow(location);
    return location[1];
  }

  private void assertFrozen() {
    assertTrue("WebView paused", shadowWebView.paused);
    assertTrue("WebView timers paused", shadowWebView.timersPaused);
  }

  private void assertRunning() {
    assertFalse("WebView paused", shadowWebView.paused);
    assertFalse("WebView timers paused", shadowWebView.timersPaused);
  }

  private void serverComesUp() {
    KolibriServerViewModel.getInstance().setServerReady(true);
    shadowOf(Looper.getMainLooper()).idle();
  }

  /**
   * A new process, which is the same teardown and setup JUnit does between tests: the WebView has
   * no page, so the restore is armed rather than short-circuited by the same-origin check that
   * keeps a live one.
   */
  private void relaunchAfterAForceClose() {
    tearDown();
    setUp();
  }

  /** Android's idle stop: the activity goes away and the service is torn down behind it. */
  private void serverIsStoppedWhileTheAppIsAway() {
    controller.stop();
    KolibriServerViewModel.getInstance().resetServerState();
    shadowOf(Looper.getMainLooper()).idle();
  }

  private void visitRoute(String url) {
    shadowWebView.pushEntryToHistory(url);
    webView.getWebViewClient().doUpdateVisitedHistory(webView, url, false);
  }

  private static WebResourceRequest requestFor(String url) {
    WebResourceRequest request = mock(WebResourceRequest.class);
    when(request.getUrl()).thenReturn(Uri.parse(url));
    return request;
  }

  /** A committed document, as the WebViewClient sees it — what makes the page worth keeping. */
  private void reachAPage(String url) {
    reachAPage(webView, url);
  }

  static void reachAPage(WebView webView, String url) {
    webView.loadUrl(url);
    WebViewClient client = webView.getWebViewClient();
    client.onPageStarted(webView, url, null);
    client.doUpdateVisitedHistory(webView, url, false);
    client.onPageCommitVisible(webView, url);
    client.onPageFinished(webView, url);
  }

  /** onPageFinished still fires after a failed main-frame load, for the error page. */
  private void reachAFailedPage() {
    reachAFailedPage(webView, PAGE_URL);
  }

  static void reachAFailedPage(WebView webView, String url) {
    webView.loadUrl(url);
    WebResourceRequest request = mock(WebResourceRequest.class);
    when(request.isForMainFrame()).thenReturn(true);
    WebViewClient client = webView.getWebViewClient();
    client.onPageStarted(webView, url, null);
    client.onReceivedError(webView, request, mock(WebResourceError.class));
    client.onPageCommitVisible(webView, url);
    client.onPageFinished(webView, url);
  }

  /** The WebView provider decides this, and Robolectric has none. */
  @Implements(WebViewFeature.class)
  public static class DocumentStartWebViewFeature {
    static boolean supported;

    @Implementation
    public static boolean isFeatureSupported(String feature) {
      return supported && WebViewFeature.DOCUMENT_START_SCRIPT.equals(feature);
    }
  }

  /** Holds the one document-start script the activity has added and not yet removed. */
  @Implements(WebViewCompat.class)
  public static class DocumentStartWebViewCompat {
    static String script;
    static Set<String> origins;

    @Implementation
    public static ScriptHandler addDocumentStartJavaScript(
        WebView webView, String script, Set<String> allowedOriginRules) {
      DocumentStartWebViewCompat.script = script;
      origins = allowedOriginRules;
      return () -> DocumentStartWebViewCompat.script = null;
    }
  }

  /**
   * ShadowWebView's own pause/resume flags are sticky, so they cannot tell a thaw before the freeze
   * from one after — the whole question for the onStart gate. Track the current state instead.
   */
  @Implements(WebView.class)
  public static class FreezeTrackingWebView extends ShadowWebView {
    boolean paused;
    boolean timersPaused;
    int printAdapters;

    /** WebView's clearHistory keeps the current entry; ShadowWebView's drops every entry. */
    @Implementation
    @Override
    protected void clearHistory() {
      WebHistoryItem current = copyBackForwardList().getCurrentItem();
      super.clearHistory();
      if (current != null) {
        pushEntryToHistory(current.getUrl());
      }
    }

    @Implementation
    @Override
    protected void onPause() {
      super.onPause();
      paused = true;
    }

    @Implementation
    @Override
    protected void onResume() {
      super.onResume();
      paused = false;
    }

    @Implementation
    protected void pauseTimers() {
      timersPaused = true;
    }

    @Implementation
    protected void resumeTimers() {
      timersPaused = false;
    }

    @Implementation
    public PrintDocumentAdapter createPrintDocumentAdapter(String documentName) {
      printAdapters++;
      return new PrintDocumentAdapter() {
        @Override
        public void onLayout(
            PrintAttributes oldAttributes,
            PrintAttributes newAttributes,
            CancellationSignal cancellationSignal,
            LayoutResultCallback callback,
            Bundle extras) {}

        @Override
        public void onWrite(
            PageRange[] pages,
            ParcelFileDescriptor destination,
            CancellationSignal cancellationSignal,
            WriteResultCallback callback) {}
      };
    }
  }
}
