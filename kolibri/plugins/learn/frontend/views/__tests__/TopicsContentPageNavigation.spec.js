import { ref } from 'vue';
import { render, screen } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import AppError from 'kolibri/components/error/AppError';
import router from 'kolibri/router';
import { clearError, error } from 'kolibri/utils/appError';
import { createTranslator } from 'kolibri/utils/i18n';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import TrackProgressResource from 'kolibri-common/apiResources/TrackProgressResource';
/* eslint-disable import-x/named */
import useChannels, { useChannelsMock } from 'kolibri-common/composables/useChannels';
import { setCurrentDevice } from '../../composables/useDevices';
/* eslint-enable import-x/named */
import makeStore from '../../__tests__/utils/makeStore';
import NotificationsRootHost from '../../__tests__/utils/NotificationsRootHost';
import { back, navigate } from '../../__tests__/utils/navigation';
import notFound from '../../__tests__/utils/notFound';
import pending from '../../__tests__/utils/pending';
import { PageNames } from '../../constants';
import clearErrorOnNavigation from '../../routes/clearErrorOnNavigation';
import seedBaseLanguages from '../../routes/seedBaseLanguages';
import TopicsContentPage from '../TopicsContentPage';

jest.mock('kolibri/urls');
jest.mock('kolibri/client');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri-common/apiResources/TrackProgressResource');
jest.mock('kolibri-common/composables/useChannels');
jest.mock('../../composables/useCoreLearn');
jest.mock('../../composables/useDevices');
jest.mock('../../composables/useDownloadRequests');

const CHANNEL_ID = 'channel-id';

function makeResource(id, title = `Resource ${id}`) {
  return {
    id,
    content_id: `content-${id}`,
    channel_id: CHANNEL_ID,
    kind: 'document',
    title,
    ancestors: [{ id: 'root', title: 'Channel' }],
    parent: 'root',
    files: [],
    options: {},
    assessmentmetadata: null,
  };
}

describe('TopicsContentPage entered without base_languages', () => {
  const NEUTRAL = 'NEUTRAL';
  const DEVICE_X = 'device-x';
  const DEVICE_Y = 'device-y';
  const { resourceNotFoundHeader$ } = createTranslator(AppError.name, AppError.$trs);
  let vueRouter;
  let fetchChannels;
  let responses;

  function goToResource(id, { deviceId, query } = {}) {
    return navigate({ name: PageNames.TOPICS_CONTENT, params: { id, deviceId }, query });
  }

  async function enterFromAnotherResource() {
    await goToResource('a', { query: { base_languages: 'en' } });
    expectResource('Resource a');
    ContentNodeResource.retrieve.mockClear();
    fetchChannels.mockClear();
    await goToResource('b');
  }

  function expectResource(title) {
    expect(screen.getByTestId('contentPage')).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(title);
  }

  const entries = [
    ['another page', () => goToResource('b')],
    ['another resource', enterFromAnotherResource],
  ];

  beforeAll(() => {
    vueRouter = router.initRoutes([
      { name: NEUTRAL, path: '/neutral', component: { render: h => h('h1', NEUTRAL) } },
      {
        name: PageNames.TOPICS_CONTENT,
        path: '/topics/:deviceId?/c/:id',
        component: TopicsContentPage,
        props: true,
      },
    ]);
    router.beforeEach(clearErrorOnNavigation);
    router.afterEach(seedBaseLanguages);
  });

  beforeEach(async () => {
    document.title = '';
    responses = {};
    ContentNodeResource.retrieve.mockReset();
    ContentNodeResource.retrieve.mockImplementation(
      (id, { params }) =>
        responses[`${id}@${params.baseurl}`] || responses[id] || Promise.resolve(makeResource(id)),
    );
    TrackProgressResource.create.mockReset();
    TrackProgressResource.create.mockResolvedValue({});
    fetchChannels = jest.fn(() => Promise.resolve([]));
    useChannels.mockImplementation(() =>
      useChannelsMock({
        channelsMap: ref({ [CHANNEL_ID]: { id: CHANNEL_ID, name: 'test channel' } }),
        fetchChannels,
      }),
    );
    await navigate({ name: NEUTRAL });
    clearError();
    render(NotificationsRootHost, { store: makeStore(), router: vueRouter });
  });

  it.each(entries)('renders the resource once when entered from %s', async (_, enter) => {
    await enter();
    expectResource('Resource b');
    expect(router.currentRoute.query.base_languages).toEqual(expect.any(String));
    expect(ContentNodeResource.retrieve).toHaveBeenCalledTimes(1);
    expect(fetchChannels).toHaveBeenCalledTimes(1);
  });

  it.each(entries)('shows a missing resource as not found from %s', async (_, enter) => {
    responses.b = Promise.reject(notFound());
    await enter();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(resourceNotFoundHeader$());
    expect(document.title).toBe('Error - Kolibri');
  });

  it('returns from a missing resource to the previous page', async () => {
    responses.b = Promise.reject(notFound());
    await goToResource('b');
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(resourceNotFoundHeader$());
    await back();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(NEUTRAL);
    expect(error.value).toBeNull();
  });

  it('returns from a missing resource to the previous resource', async () => {
    responses.b = Promise.reject(notFound());
    await enterFromAnotherResource();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(resourceNotFoundHeader$());
    ContentNodeResource.retrieve.mockClear();
    await back();
    expectResource('Resource a');
    expect(ContentNodeResource.retrieve).toHaveBeenCalledTimes(1);
  });

  it('renders a resource on another device', async () => {
    await goToResource('b', { deviceId: DEVICE_X });
    expectResource('Resource b');
    expect(router.currentRoute.query.base_languages).toEqual(expect.any(String));
    expect(ContentNodeResource.retrieve).toHaveBeenCalledTimes(1);
    expect(ContentNodeResource.retrieve).toHaveBeenCalledWith('b', {
      params: { baseurl: `http://${DEVICE_X}` },
    });
  });

  it('keeps the newer resource when an older response lands last', async () => {
    const older = pending();
    responses.a = older.promise;
    await goToResource('a');
    await goToResource('b');
    older.resolve(makeResource('a'));
    await flushPromises();
    expectResource('Resource b');
  });

  it('ignores the failure of an older request while the newer one loads', async () => {
    const older = pending();
    const newer = pending();
    responses.a = older.promise;
    responses.b = newer.promise;
    await goToResource('a');
    await goToResource('b');
    older.reject(notFound());
    await flushPromises();
    expect(error.value).toBeNull();
    newer.resolve(makeResource('b'));
    await flushPromises();
    expectResource('Resource b');
    expect(error.value).toBeNull();
  });

  it('renders the next resource when the progress session of the previous one starts late', async () => {
    const session = pending();
    const next = pending();
    TrackProgressResource.create.mockReturnValueOnce(session.promise);
    responses.b = next.promise;
    await goToResource('a');
    expectResource('Resource a');
    await goToResource('b');
    session.resolve({ session_id: 'session-a', time_spent: 5 });
    await flushPromises();
    next.resolve(makeResource('b'));
    await flushPromises();
    expectResource('Resource b');
  });

  it('loads the same resource again when the device changes', async () => {
    const older = pending();
    responses[`a@http://${DEVICE_X}`] = older.promise;
    responses[`a@http://${DEVICE_Y}`] = Promise.resolve(makeResource('a', 'From device Y'));
    await goToResource('a', { deviceId: DEVICE_X });
    await goToResource('a', { deviceId: DEVICE_Y });
    older.resolve(makeResource('a', 'From device X'));
    await flushPromises();
    expectResource('From device Y');
  });

  it('sends no content requests for a device lookup that lands after a newer load', async () => {
    const lookup = pending();
    setCurrentDevice.mockReturnValueOnce(lookup.promise);
    await goToResource('a', { deviceId: DEVICE_X });
    await goToResource('b', { deviceId: DEVICE_X });
    lookup.resolve({ id: DEVICE_X, base_url: `http://${DEVICE_X}` });
    await flushPromises();
    expectResource('Resource b');
    expect(ContentNodeResource.retrieve).toHaveBeenCalledTimes(1);
    expect(fetchChannels).toHaveBeenCalledTimes(1);
  });

  it('does not report a failed request after the page is left', async () => {
    const request = pending();
    responses.a = request.promise;
    await goToResource('a');
    expect(ContentNodeResource.retrieve).toHaveBeenCalledTimes(1);
    await navigate({ name: NEUTRAL });
    request.reject(notFound());
    await flushPromises();
    expect(error.value).toBeNull();
  });
});
