import { screen } from '@testing-library/vue';
import usePageTitle from 'kolibri/composables/usePageTitle';
import AppBarPage from 'kolibri/components/pages/AppBarPage';
import NotificationsRoot from 'kolibri/components/pages/NotificationsRoot';
import AppError from 'kolibri/components/error/AppError';
import { clearError, error, handleError } from 'kolibri/utils/appError';
import router from '../router';
import { disableWhileFocused, renderAt as renderRouterAt, titledPage } from './utils/routeFocus';

jest.mock('kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationResource');
jest.mock(
  'kolibri/components/pages/NotificationsRoot/internal/PingbackNotificationDismissedResource',
);
// In jsdom, a newly mounted SideNav focuses its hidden first menu item, which a browser refuses.
jest.mock('kolibri/components/pages/AppBarPage/internal/SideNav', () => ({
  name: 'SideNav',
  render: h => h('div'),
}));

const PAGE_CONTROL = 'Page control';
const PERSISTENT = 'Persistent control';

const Page = titledPage('Page title', h => [h('button', PAGE_CONTROL)]);

const PageWithOwnError = {
  name: 'PageWithOwnError',
  setup() {
    usePageTitle('Own error title', { hasOwnErrorPage: true });
    return { error };
  },
  render(h) {
    return h('div', [
      this.error
        ? h(AppError)
        : h('div', { attrs: { role: 'main' } }, [
            h('h1', 'Own error title'),
            h('button', PAGE_CONTROL),
          ]),
    ]);
  },
};

const LINKS = {
  untitled: 'To a page whose title is empty while it loads',
  lateRegistration: 'To a page that registers no title while it loads',
};

const Home = titledPage('Home title', h => [
  h('router-link', { props: { to: '/untitled-loading' } }, LINKS.untitled),
  h('router-link', { props: { to: '/late-registration' } }, LINKS.lateRegistration),
]);

const UntitledLoading = {
  name: 'UntitledLoading',
  setup() {
    usePageTitle(() => '');
  },
  render: h => h(AppBarPage, [h('div', 'loading')]),
};

const LateRegistration = {
  name: 'LateRegistration',
  render: h => h(AppBarPage, [h('div', 'loading')]),
};

const App = {
  name: 'App',
  render(h) {
    return h('div', [
      h('button', PERSISTENT),
      h(NotificationsRoot, {
        props: { authorizedRole: 'learner' },
        scopedSlots: { default: () => h('router-view') },
      }),
    ]);
  },
};

describe('focus when an error screen replaces the page', () => {
  let vueRouter;
  beforeAll(() => {
    vueRouter = router.initRoutes([
      { name: 'PAGE', path: '/page', component: Page },
      { name: 'OWN_ERROR', path: '/own-error', component: PageWithOwnError },
      { name: 'HOME', path: '/home', component: Home },
      { name: 'UNTITLED_LOADING', path: '/untitled-loading', component: UntitledLoading },
      { name: 'LATE_REGISTRATION', path: '/late-registration', component: LateRegistration },
    ]);
  });

  function renderAt(path) {
    return renderRouterAt(vueRouter, path, App);
  }

  afterEach(async () => {
    clearError();
    await global.flushPromises();
  });

  const ERRORS = [
    ['error', 'boom'],
    ['not-authorized', { response: { status: 403 } }],
  ];

  it.each(ERRORS)(
    "moves focus from a page control to NotificationsRoot's %s screen <h1>",
    async (_, err) => {
      await renderAt('/page');
      screen.getByRole('button', { name: PAGE_CONTROL }).focus();
      handleError(err);
      await global.flushPromises();
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveFocus();
    },
  );

  describe.each(ERRORS)("NotificationsRoot's %s screen", (_, err) => {
    it.each(['untitled', 'lateRegistration'])(
      'takes focus from a link to a %s page still loading',
      async page => {
        await renderAt('/home');
        const link = screen.getByRole('link', { name: LINKS[page] });
        link.focus();
        link.click();
        await global.flushPromises();
        handleError(err);
        await global.flushPromises();
        const headings = screen.getAllByRole('heading', { level: 1 });
        expect(headings).toHaveLength(1);
        expect(headings[0]).toHaveFocus();
      },
    );
  });

  it('moves focus to the <h1> of an AppError the page renders itself', async () => {
    await renderRouterAt(vueRouter, '/own-error');
    screen.getByRole('button', { name: PAGE_CONTROL }).focus();
    handleError('boom');
    await global.flushPromises();
    expect(screen.getByRole('heading', { level: 1 })).toHaveFocus();
  });

  it('moves focus to the error screen <h1> from a page control disabled while focused', async () => {
    await renderAt('/page');
    disableWhileFocused(screen.getByRole('button', { name: PAGE_CONTROL }));
    handleError('boom');
    await global.flushPromises();
    expect(screen.getByRole('heading', { level: 1 })).toHaveFocus();
  });

  it('leaves focus on a control the error screen does not remove', async () => {
    await renderAt('/page');
    const persistent = screen.getByRole('button', { name: PERSISTENT });
    persistent.focus();
    handleError('boom');
    await global.flushPromises();
    expect(persistent).toHaveFocus();
  });

  it('leaves focus alone when nothing held it', async () => {
    await renderAt('/page');
    document.activeElement.blur();
    handleError('boom');
    await global.flushPromises();
    expect(document.body).toHaveFocus();
  });
});
