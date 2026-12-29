import { ref } from 'vue';
import { render, screen } from '@testing-library/vue';
import flushPromises from 'flush-promises';
import AppError from 'kolibri/components/error/AppError';
import { ContentNodeKinds } from 'kolibri/constants';
import router from 'kolibri/router';
import { clearError, error } from 'kolibri/utils/appError';
import { createTranslator } from 'kolibri/utils/i18n';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
/* eslint-disable import-x/named */
import useBaseSearch, { useBaseSearchMock } from 'kolibri-common/composables/useBaseSearch';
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
import TopicsPage from '../TopicsPage';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('kolibri-common/composables/useBaseSearch');
jest.mock('kolibri-common/composables/useChannels');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/useDevices');

const NEUTRAL = 'NEUTRAL';
const CHANNEL_ID = 'channel-id';
const DEVICE_ID = 'd'.repeat(32);
const { resourceNotFoundHeader$ } = createTranslator(AppError.name, AppError.$trs);

function makeFolder(id) {
  return {
    id,
    title: `Folder ${id}`,
    channel_id: CHANNEL_ID,
    ancestors: [{ id: 'root', title: 'Channel' }],
    parent: 'root',
    children: {
      results: [{ id: `${id}-child`, kind: ContentNodeKinds.TOPIC, is_leaf: false }],
      more: null,
    },
  };
}

function expectOnlyHeading(text) {
  const headings = screen.getAllByRole('heading', { level: 1 });
  expect(headings).toHaveLength(1);
  expect(headings[0]).toHaveTextContent(text);
}

describe('TopicsPage entered without base_languages', () => {
  let vueRouter;
  let fetchChannels;
  let responses;

  beforeAll(() => {
    vueRouter = router.initRoutes([
      { name: NEUTRAL, path: '/neutral', component: { render: h => h('h1', NEUTRAL) } },
      {
        name: PageNames.TOPICS_TOPIC_SEARCH,
        path: '/topics/:deviceId([a-f0-9]{32})?/t/:id/search',
        component: TopicsPage,
        props: true,
      },
      {
        name: PageNames.TOPICS_TOPIC,
        path: '/topics/:deviceId([a-f0-9]{32})?/t/:id/:subtopic?/folders',
        component: TopicsPage,
        props: true,
      },
    ]);
    router.beforeEach(clearErrorOnNavigation);
    router.afterEach(seedBaseLanguages);
  });

  function goToFolder(id, { name = PageNames.TOPICS_TOPIC, deviceId, query } = {}) {
    return navigate({ name, params: { id, deviceId }, query });
  }

  beforeEach(async () => {
    document.title = '';
    responses = {};
    ContentNodeResource.fetchTree.mockReset();
    const respond = id => responses[id] || Promise.resolve(makeFolder(id));
    ContentNodeResource.fetchTree.mockImplementation(({ id }) => respond(id));
    ContentNodeResource.retrieve.mockImplementation(respond);
    fetchChannels = jest.fn(() => Promise.resolve([]));
    useChannels.mockImplementation(() =>
      useChannelsMock({
        channelsMap: ref({ [CHANNEL_ID]: { id: CHANNEL_ID, name: 'Channel' } }),
        fetchChannels,
      }),
    );
    useBaseSearch.mockImplementation(() =>
      useBaseSearchMock({ currentRoute: () => router.currentRoute }),
    );
    await navigate({ name: NEUTRAL });
    clearError();
    render(NotificationsRootHost, { store: makeStore(), router: vueRouter });
  });

  describe.each([PageNames.TOPICS_TOPIC, PageNames.TOPICS_TOPIC_SEARCH])('on %s', name => {
    async function enterFromAnotherFolder() {
      await goToFolder('a', { name, query: { base_languages: 'en' } });
      expectOnlyHeading('Folder a');
      ContentNodeResource.fetchTree.mockClear();
      fetchChannels.mockClear();
      await goToFolder('b', { name });
    }

    const entries = [
      ['another page', () => goToFolder('b', { name })],
      ['another folder', enterFromAnotherFolder],
    ];

    it.each(entries)('renders the folder once when entered from %s', async (_, enter) => {
      await enter();
      expectOnlyHeading('Folder b');
      expect(router.currentRoute.name).toBe(name);
      expect(router.currentRoute.query.base_languages).toEqual(expect.any(String));
      expect(ContentNodeResource.fetchTree).toHaveBeenCalledTimes(1);
      expect(fetchChannels).toHaveBeenCalledTimes(1);
    });

    it.each(entries)('shows a missing folder as not found from %s', async (_, enter) => {
      responses.b = Promise.reject(notFound());
      await enter();
      expectOnlyHeading(resourceNotFoundHeader$());
      expect(document.title).toBe('Error - Kolibri');
    });

    it('returns from a missing folder to the previous folder', async () => {
      responses.b = Promise.reject(notFound());
      await enterFromAnotherFolder();
      expectOnlyHeading(resourceNotFoundHeader$());
      ContentNodeResource.fetchTree.mockClear();
      await back();
      expectOnlyHeading('Folder a');
      expect(ContentNodeResource.fetchTree).toHaveBeenCalledTimes(1);
    });

    it('renders a folder on another device', async () => {
      await goToFolder('b', { name, deviceId: DEVICE_ID });
      expectOnlyHeading('Folder b');
      expect(router.currentRoute.query.base_languages).toEqual(expect.any(String));
      expect(ContentNodeResource.fetchTree).toHaveBeenCalledTimes(1);
      expect(ContentNodeResource.fetchTree).toHaveBeenCalledWith({
        id: 'b',
        params: expect.objectContaining({ baseurl: `http://${DEVICE_ID}` }),
      });
    });
  });

  it('keeps the newer folder when an older response lands last', async () => {
    const older = pending();
    responses.a = older.promise;
    await goToFolder('a');
    await goToFolder('b');
    older.resolve(makeFolder('a'));
    await flushPromises();
    expectOnlyHeading('Folder b');
  });

  it('ignores the failure of an older request while the newer one loads', async () => {
    const older = pending();
    const newer = pending();
    responses.a = older.promise;
    responses.b = newer.promise;
    await goToFolder('a');
    await goToFolder('b');
    older.reject(notFound());
    await flushPromises();
    expect(error.value).toBeNull();
    newer.resolve(makeFolder('b'));
    await flushPromises();
    expectOnlyHeading('Folder b');
    expect(error.value).toBeNull();
  });

  it('sends no content requests for a device lookup that lands after a newer load', async () => {
    const lookup = pending();
    setCurrentDevice.mockReturnValueOnce(lookup.promise);
    await goToFolder('a', { deviceId: DEVICE_ID });
    await goToFolder('b', { deviceId: DEVICE_ID });
    lookup.resolve({ id: DEVICE_ID, base_url: `http://${DEVICE_ID}` });
    await flushPromises();
    expectOnlyHeading('Folder b');
    expect(ContentNodeResource.fetchTree).toHaveBeenCalledTimes(1);
    expect(fetchChannels).toHaveBeenCalledTimes(1);
  });

  it('does not report a failed request after the page is left', async () => {
    const request = pending();
    responses.a = request.promise;
    await goToFolder('a');
    expect(ContentNodeResource.fetchTree).toHaveBeenCalledTimes(1);
    await navigate({ name: NEUTRAL });
    request.reject(notFound());
    await flushPromises();
    expect(error.value).toBeNull();
  });
});
