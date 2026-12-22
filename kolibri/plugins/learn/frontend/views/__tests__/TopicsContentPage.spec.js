import { reactive, ref } from 'vue';
import { useRoute } from 'vue-router/composables';
import { shallowMount, createLocalVue } from '@vue/test-utils';
import { render, screen, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import flushPromises from 'flush-promises';
import logging from 'kolibri-logging';
import client from 'kolibri/client';
import useUser from 'kolibri/composables/useUser';
import { handleApiError } from 'kolibri/utils/appError';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { ContentNodeKinds, UserKinds } from 'kolibri/constants';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import Modalities from 'kolibri-constants/Modalities';
// eslint-disable-next-line import-x/named
import useChannels, { useChannelsMock } from 'kolibri-common/composables/useChannels';
import ContentNodeProgressResource from 'kolibri-common/apiResources/ContentNodeProgressResource';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import makeStore from '../../__tests__/utils/makeStore';
import pending from '../../__tests__/utils/pending';
import { PageNames } from '../../constants';
import AlsoInThis from '../AlsoInThis';
import LearningActivityBar from '../LearningActivityBar';
import TopicsContentPage from '../TopicsContentPage';
/* eslint-disable import-x/named */
import useDownloadRequests, {
  useDownloadRequestsMock,
} from '../../composables/useDownloadRequests';
import useCoreLearn, { useCoreLearnMock } from '../../composables/useCoreLearn';
import { currentDeviceData } from '../../composables/currentDeviceData';
/* eslint-enable import-x/named */

jest.mock('kolibri/utils/appError', () => ({
  ...jest.requireActual('kolibri/utils/appError'),
  handleApiError: jest.fn(),
}));
jest.mock('kolibri/urls');
jest.mock('kolibri/client');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('../../composables/useDownloadRequests');
jest.mock('kolibri-common/composables/useChannels');
jest.mock('../../composables/useCoreLearn');
jest.mock('../../composables/currentDeviceData');
jest.mock('../../composables/useDevices');
jest.mock('vue-router/composables', () => ({
  useRoute: jest.fn(() => ({ params: {}, query: {}, name: null })),
  useRouter: jest.fn(() => ({ push: jest.fn(), currentRoute: {} })),
}));

const CONTENT_ID = 'content-id';
const CHANNEL_ID = 'channel-id';

const localVue = createLocalVue();

// see `makeWrapper` for `params`
async function makeAuthWrapper(params) {
  return await makeWrapper({ ...params, isUserLoggedIn: true });
}

// see `makeWrapper` for `params`
async function makeAuthWrapperWithRemoteContent(params) {
  return await makeAuthWrapper({
    ...params,
    propsData: {
      deviceId: 'remote-device-id', // non-null device ID means that the content is remote
      ...params?.propsData,
    },
  });
}

async function makeWrapper({
  propsData = {},
  isContentAdminImported = false,
  isUserLoggedIn = false,
} = {}) {
  const store = makeStore();
  ContentNodeResource.list.mockResolvedValue([]);
  ContentNodeResource.retrieve.mockResolvedValue({
    id: CONTENT_ID,
    admin_imported: isContentAdminImported,
    channel_id: CHANNEL_ID,
  });

  const wrapper = shallowMount(TopicsContentPage, {
    propsData: {
      id: CONTENT_ID,
      ...propsData,
    },
    data: () => ({ isUserLoggedIn }),
    store,
    localVue,
    stubs: {
      LearningActivityBar: {
        name: 'LearningActivityBar',
        propsData: {
          resourceTitle: 'Test Title',
          loading: false,
        },
        template: '<div></div>',
      },
      ContentPage: {
        name: 'ContentPage',
        template: '<div><slot></slot></div>',
      },
    },
  });
  await flushPromises();
  return wrapper;
}

function assertBookmarkButtonIsDisplayed(wrapper) {
  expect(
    wrapper.findComponent({ name: 'LearningActivityBar' }).attributes('showbookmark'),
  ).toBeTruthy();
}

function assertBookmarkButtonIsNotDisplayed(wrapper) {
  expect(
    wrapper.findComponent({ name: 'LearningActivityBar' }).attributes('showbookmark'),
  ).toBeFalsy();
}

function assertDownloadButtonIsDisplayed(wrapper) {
  expect(
    wrapper.findComponent({ name: 'LearningActivityBar' }).attributes('showdownloadbutton'),
  ).toBeTruthy();
}

function assertDownloadButtonIsNotDisplayed(wrapper) {
  expect(
    wrapper.findComponent({ name: 'LearningActivityBar' }).attributes('showdownloadbutton'),
  ).toBeFalsy();
}

describe('TopicsContentPage', () => {
  beforeEach(() => {
    // reset back to defaults
    useChannels.mockImplementation(() =>
      useChannelsMock({
        channelsMap: ref({
          [CHANNEL_ID]: {
            id: CHANNEL_ID,
            name: 'test channel',
            root: 'test root',
            thumbnail: 'test thumbnail',
          },
        }),
      }),
    );
  });
  afterEach(() => {
    // reset back to defaults
    useDownloadRequests.mockImplementation(() => useDownloadRequestsMock());
    useChannels.mockImplementation(() => useChannelsMock());
  });

  it('smoke test', async () => {
    const wrapper = await makeWrapper();
    expect(wrapper.exists()).toBe(true);
  });

  it('shows the Learning Activity Bar', async () => {
    const wrapper = await makeWrapper();
    expect(wrapper.find('[data-testid="learningActivityBar"]').exists()).toBeTruthy();
  });

  it('shows the Content Page', async () => {
    const wrapper = await makeWrapper();
    expect(wrapper.find('[data-testid="contentPage"]').exists()).toBeTruthy();
  });

  describe(`remote download and bookmark`, () => {
    describe(`when a user is not logged in`, () => {
      it(`instructs 'LearningActivityBar' to not show the bookmark button`, async () => {
        const wrapper = await makeWrapper();
        assertBookmarkButtonIsNotDisplayed(wrapper);
      });

      it(`instructs 'LearningActivityBar' to not show the download button`, async () => {
        const wrapper = await makeWrapper();
        assertDownloadButtonIsNotDisplayed(wrapper);
      });
    });

    describe(`when a user is logged in`, () => {
      describe(`when content is not remote`, () => {
        let wrapper;
        beforeEach(async () => {
          wrapper = await makeAuthWrapper();
        });

        it(`instructs 'LearningActivityBar' to show the bookmark button`, () => {
          assertBookmarkButtonIsDisplayed(wrapper);
        });

        it(`instructs 'LearningActivityBar' to not show the download button`, () => {
          assertDownloadButtonIsNotDisplayed(wrapper);
        });
      });

      describe(`for remote content that was imported by an admin`, () => {
        let wrapper;
        beforeEach(async () => {
          wrapper = await makeAuthWrapperWithRemoteContent({
            isContentAdminImported: true,
          });
        });

        it(`instructs 'LearningActivityBar' to show the bookmark button`, () => {
          assertBookmarkButtonIsDisplayed(wrapper);
        });

        it(`instructs 'LearningActivityBar' to not show the download button`, () => {
          assertDownloadButtonIsNotDisplayed(wrapper);
        });
      });

      describe(`for remote content that was downloaded by a learner (and not imported by an admin)`, () => {
        let wrapper;
        beforeEach(async () => {
          useDownloadRequests.mockImplementation(() =>
            useDownloadRequestsMock({
              downloadRequestMap: {
                [CONTENT_ID]: {
                  id: CONTENT_ID,
                  status: 'COMPLETED',
                },
              },
            }),
          );
          wrapper = await makeAuthWrapperWithRemoteContent();
        });

        it(`instructs 'LearningActivityBar' to show the bookmark button`, () => {
          assertBookmarkButtonIsDisplayed(wrapper);
        });

        it(`instructs 'LearningActivityBar' to not show the download button`, () => {
          assertDownloadButtonIsNotDisplayed(wrapper);
        });
      });

      describe(`for remote content that is being downloaded by a learner (and not imported by an admin)`, () => {
        let wrapper;
        beforeEach(async () => {
          useDownloadRequests.mockImplementation(() =>
            useDownloadRequestsMock({
              downloadRequestMap: {
                [CONTENT_ID]: {
                  id: CONTENT_ID,
                  status: 'PENDING',
                },
              },
            }),
          );
          useCoreLearn.mockImplementation(() =>
            useCoreLearnMock({
              canAddDownloads: () => true,
            }),
          );
          wrapper = await makeAuthWrapperWithRemoteContent();
        });

        it(`instructs 'LearningActivityBar' to not show the bookmark button`, () => {
          assertBookmarkButtonIsNotDisplayed(wrapper);
        });

        it(`instructs 'LearningActivityBar' to show the download button as disabled`, () => {
          assertDownloadButtonIsDisplayed(wrapper);
          expect(
            wrapper.findComponent({ name: 'LearningActivityBar' }).attributes('isdownloading'),
          ).toBeTruthy();
        });
      });

      describe(`for remote content that hasn't been downloaded by a learner or imported by an admin yet`, () => {
        let wrapper;
        beforeEach(async () => {
          wrapper = await makeAuthWrapperWithRemoteContent();
        });

        it(`instructs 'LearningActivityBar' to not show the bookmark button`, () => {
          assertBookmarkButtonIsNotDisplayed(wrapper);
        });

        it(`instructs 'LearningActivityBar' to show the download button`, () => {
          assertDownloadButtonIsDisplayed(wrapper);
        });

        it(`clicking the download button calls 'addDownloadRequest' with content in the payload`, async () => {
          const addDownloadRequest = jest.fn();
          useDownloadRequests.mockImplementation(() =>
            useDownloadRequestsMock({
              downloadRequestMap: {},
              addDownloadRequest,
            }),
          );
          wrapper = await makeAuthWrapperWithRemoteContent();
          wrapper.findComponent({ name: 'LearningActivityBar' }).vm.$emit('download');

          expect(addDownloadRequest).toHaveBeenCalledTimes(1);
          expect(addDownloadRequest).toHaveBeenCalledWith({
            admin_imported: false,
            id: CONTENT_ID,
            channel_id: CHANNEL_ID,
          });
        });
      });
    });
  });

  describe('page title', () => {
    const RESOURCE_TITLE = 'Resource title';
    const CHANNEL_TITLE = 'Channel title';
    const resource = {
      id: CONTENT_ID,
      content_id: 'content-content-id',
      channel_id: CHANNEL_ID,
      kind: 'document',
      title: RESOURCE_TITLE,
      ancestors: [{ id: 'root', title: CHANNEL_TITLE }],
      parent: 'root',
      files: [],
      options: {},
      assessmentmetadata: null,
    };

    const practiceQuiz = {
      ...resource,
      kind: 'exercise',
      options: { modality: Modalities.QUIZ },
      assessmentmetadata: {
        assessment_item_ids: ['item-1', 'item-2'],
        mastery_model: { type: 'pre_post_test' },
      },
    };

    async function renderPage(content) {
      ContentNodeResource.retrieve.mockResolvedValue(content);
      render(TopicsContentPage, { props: { id: CONTENT_ID }, store: makeStore(), routes: [] });
      await flushPromises();
    }

    beforeEach(() => {
      document.title = '';
    });

    it('titles a resource with its title and channel, under one hidden h1', async () => {
      await renderPage(resource);
      expect(document.title).toBe(
        `${RESOURCE_TITLE} - ${CHANNEL_TITLE} - ${coreStrings.kolibriLabel$()}`,
      );
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(`${RESOURCE_TITLE} - ${CHANNEL_TITLE}`);
      expect(headings[0]).toHaveClass('visuallyhidden');
    });

    it("leaves a practice quiz's question heading as its only h1", async () => {
      await renderPage(practiceQuiz);
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).not.toHaveClass('visuallyhidden');
    });

    it("gives a guest's mastered practice quiz one hidden h1", async () => {
      client.__setPayload({ complete: true, progress: 1, pastattempts: [], extra_fields: {} });
      await renderPage(practiceQuiz);
      const headings = screen.getAllByRole('heading', { level: 1 });
      expect(headings).toHaveLength(1);
      expect(headings[0]).toHaveTextContent(RESOURCE_TITLE);
      expect(headings[0]).toHaveClass('visuallyhidden');
    });
  });

  describe('folder resources panel', () => {
    const alsoInThisStrings = crossComponentTranslator(AlsoInThis);
    const activityBarStrings = crossComponentTranslator(LearningActivityBar);
    const FOLDER_ID = 'folder';
    const PANEL_TITLE = 'Folder title';
    let route;
    let defaultRoute;

    function leaf(id) {
      return { id, title: id, kind: ContentNodeKinds.VIDEO, is_leaf: true };
    }

    function folder(id, results) {
      return {
        id,
        title: id,
        kind: ContentNodeKinds.TOPIC,
        is_leaf: false,
        children: { results, more: null },
      };
    }

    function requestError(status) {
      return Object.assign(new Error(String(status)), { response: { status } });
    }

    const RESOURCE_RGHT = 30;

    let fetchListed;
    let fetchFollowing;

    const deviceDataDefaults = currentDeviceData();

    async function openPanel({ inRoot = false } = {}) {
      const root = { id: 'root', title: PANEL_TITLE };
      ContentNodeResource.retrieve.mockResolvedValue({
        id: CONTENT_ID,
        content_id: 'content-content-id',
        channel_id: CHANNEL_ID,
        kind: ContentNodeKinds.DOCUMENT,
        title: 'Resource title',
        ancestors: inRoot ? [root] : [root, { id: FOLDER_ID, title: PANEL_TITLE }],
        parent: inRoot ? root.id : FOLDER_ID,
        rght: RESOURCE_RGHT,
        files: [],
        options: {},
        assessmentmetadata: null,
      });
      const view = render(TopicsContentPage, {
        props: { id: CONTENT_ID },
        store: makeStore(),
        routes: [
          { path: '/c/:id', name: PageNames.TOPICS_CONTENT },
          { path: '/t/:id', name: PageNames.TOPICS_TOPIC },
        ],
      });
      await flushPromises();
      await clickViewResources();
      return view;
    }

    async function clickViewResources() {
      await userEvent.click(
        await screen.findByRole('button', { name: activityBarStrings.$tr('viewTopicResources') }),
      );
      await flushPromises();
    }

    function panel() {
      return screen.getByRole('dialog', { name: PANEL_TITLE });
    }

    function linkNames() {
      return within(panel())
        .queryAllByRole('link')
        .map(link => link.textContent.replace(/\s+/g, ' ').trim());
    }

    function nextFolderName(title) {
      return `${alsoInThisStrings.$tr('nextFolder')} ${title}`;
    }

    beforeEach(() => {
      handleApiError.mockReset();
      fetchListed = jest.fn();
      fetchFollowing = jest.fn().mockResolvedValue(folder('root', []));
      ContentNodeResource.fetchTree.mockReset();
      ContentNodeResource.fetchTree.mockImplementation(request =>
        request.params.next__gt === RESOURCE_RGHT ? fetchFollowing(request) : fetchListed(request),
      );
      route = reactive({ params: {}, query: { base_languages: 'es' }, name: null });
      defaultRoute = useRoute.getMockImplementation();
      useRoute.mockImplementation(() => route);
    });

    afterEach(() => {
      currentDeviceData.mockReturnValue(deviceDataDefaults);
      useRoute.mockImplementation(defaultRoute);
    });

    it.each([
      ['a folder', {}, FOLDER_ID],
      ['the root of its channel', { inRoot: true }, 'root'],
    ])(
      'lists the siblings and next folder of a resource in %s, in the language of the route',
      async (_, options, parentId) => {
        const params = expect.objectContaining({ base_languages: 'es' });
        fetchListed.mockResolvedValue(folder(parentId, [leaf('sibling')]));
        fetchFollowing.mockResolvedValue(
          folder('root', [leaf('later resource'), folder('later folder', [])]),
        );
        await openPanel(options);
        expect(fetchListed).toHaveBeenCalledWith({ id: parentId, params });
        expect(fetchFollowing).toHaveBeenCalledWith({ id: 'root', params });
        expect(linkNames()).toEqual([
          expect.stringContaining('sibling'),
          nextFolderName('later folder'),
        ]);
      },
    );

    it('offers nothing when the folder is not found', async () => {
      fetchListed.mockRejectedValue(requestError(404));
      fetchFollowing.mockResolvedValue(folder('root', [folder('later folder', [])]));
      await openPanel();
      expect(linkNames()).toEqual([]);
      expect(within(panel()).queryByRole('progressbar')).not.toBeInTheDocument();
      expect(handleApiError).not.toHaveBeenCalled();
      await userEvent.click(
        within(panel()).getByRole('button', { name: coreStrings.closeAction$() }),
      );
      await clickViewResources();
      expect(fetchListed).toHaveBeenCalledTimes(1);
    });

    it('offers no next folder when nothing after the resource is in the language', async () => {
      fetchListed.mockResolvedValue(folder(FOLDER_ID, [leaf('sibling')]));
      fetchFollowing.mockResolvedValue({ id: 'root', title: 'root' });
      await openPanel();
      expect(linkNames()).toEqual([expect.stringContaining('sibling')]);
    });

    it('keeps the resource open when the tree request fails, and retries on reopening', async () => {
      const consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
      // loglevel binds the console's methods when the level is set.
      logging.setLevel('error');
      handleApiError.mockImplementation(
        jest.requireActual('kolibri/utils/appError').handleApiError,
      );
      const error = requestError(500);
      fetchListed
        .mockRejectedValueOnce(error)
        .mockResolvedValue(folder(FOLDER_ID, [leaf('sibling')]));
      await openPanel();
      expect(screen.getByTestId('contentPage')).toBeInTheDocument();
      expect(consoleError).toHaveBeenCalledWith(expect.any(String), error);
      expect(within(panel()).queryByRole('progressbar')).not.toBeInTheDocument();
      await userEvent.click(
        within(panel()).getByRole('button', { name: coreStrings.closeAction$() }),
      );
      await clickViewResources();
      expect(linkNames()).toEqual([expect.stringContaining('sibling')]);
      logging.setLevel('silent');
      consoleError.mockRestore();
    });

    it("shows a logged-in learner's progress on the siblings", async () => {
      currentDeviceData.mockReturnValue({});
      const { session, setSession } = useUser();
      const guestSession = { ...session.value };
      setSession({ session: { ...guestSession, kind: [UserKinds.LEARNER], user_id: 'learner' } });
      const sibling = { ...leaf('sibling'), content_id: 'sibling-content-id' };
      fetchListed.mockResolvedValue(folder(FOLDER_ID, [sibling]));
      const fetchProgress = jest
        .spyOn(ContentNodeProgressResource, 'fetchTree')
        .mockImplementation(({ id, params }) =>
          Promise.resolve(
            id === FOLDER_ID && params.depth === 1 && params.base_languages === 'es'
              ? [{ content_id: sibling.content_id, progress: 0.4 }]
              : [],
          ),
        );
      await openPanel();
      const link = within(panel()).getByRole('link');
      expect(within(link).getAllByRole('progressbar')[0]).toHaveAttribute('aria-valuenow', '40');
      fetchProgress.mockRestore();
      setSession({ session: guestSession });
    });

    it('lists the siblings of the new language when it changes, whichever lands last', async () => {
      const esSiblings = pending();
      fetchListed.mockImplementation(({ params }) =>
        params.base_languages === 'es'
          ? esSiblings.promise
          : Promise.resolve(folder(FOLDER_ID, [leaf('fr sibling')])),
      );
      await openPanel();
      expect(within(panel()).getByRole('progressbar')).toBeInTheDocument();
      route.query = { base_languages: 'fr' };
      await flushPromises();
      esSiblings.resolve(folder(FOLDER_ID, [leaf('es sibling')]));
      await flushPromises();
      expect(linkNames()).toEqual([expect.stringContaining('fr sibling')]);
    });

    it('keeps the listed siblings when no later one is in the language', async () => {
      const more = { id: FOLDER_ID, params: { base_languages: 'es', next__gt: 1 } };
      const esFolder = folder(FOLDER_ID, [leaf('es sibling')]);
      esFolder.children.more = more;
      // The tree endpoint omits `children` for a node with no visible children.
      const { children, ...emptyPage } = folder(FOLDER_ID, []); // eslint-disable-line no-unused-vars
      fetchListed.mockResolvedValueOnce(esFolder).mockResolvedValueOnce(emptyPage);
      await openPanel();
      await userEvent.click(within(panel()).getByText(coreStrings.viewMoreAction$()));
      await flushPromises();
      expect(fetchListed).toHaveBeenLastCalledWith(more);
      expect(handleApiError).not.toHaveBeenCalled();
      expect(linkNames()).toEqual([expect.stringContaining('es sibling')]);
      expect(within(panel()).queryByText(coreStrings.viewMoreAction$())).not.toBeInTheDocument();
    });

    it('drops more siblings of the previous language that land after a change', async () => {
      const more = { id: FOLDER_ID, params: { base_languages: 'es', next__gt: 1 } };
      const esFolder = folder(FOLDER_ID, [leaf('es sibling')]);
      esFolder.children.more = more;
      const moreSiblings = pending();
      fetchListed
        .mockResolvedValueOnce(esFolder)
        .mockReturnValueOnce(moreSiblings.promise)
        .mockResolvedValueOnce(folder(FOLDER_ID, [leaf('fr sibling')]));
      await openPanel();
      await userEvent.click(within(panel()).getByText(coreStrings.viewMoreAction$()));
      expect(fetchListed).toHaveBeenLastCalledWith(more);
      route.query = { base_languages: 'fr' };
      await flushPromises();
      moreSiblings.resolve(folder(FOLDER_ID, [leaf('more es sibling')]));
      await flushPromises();
      expect(linkNames()).toEqual([expect.stringContaining('fr sibling')]);
    });

    it.each([
      [
        'the language changes',
        () => {
          route.query = { base_languages: 'fr' };
        },
      ],
      [
        'another resource opens',
        rerender => {
          ContentNodeResource.retrieve.mockReturnValueOnce(new Promise(() => {}));
          return rerender({ id: 'another-id' });
        },
      ],
    ])('ignores a failed request for more siblings once %s', async (_, leave) => {
      const more = { id: FOLDER_ID, params: { base_languages: 'es', next__gt: 1 } };
      const esFolder = folder(FOLDER_ID, [leaf('es sibling')]);
      esFolder.children.more = more;
      const moreSiblings = pending();
      fetchListed
        .mockResolvedValueOnce(esFolder)
        .mockReturnValueOnce(moreSiblings.promise)
        .mockResolvedValue(folder(FOLDER_ID, [leaf('fr sibling')]));
      const { updateProps } = await openPanel();
      await userEvent.click(within(panel()).getByText(coreStrings.viewMoreAction$()));
      expect(fetchListed).toHaveBeenLastCalledWith(more);
      await leave(updateProps);
      await flushPromises();
      moreSiblings.reject(requestError(500));
      await flushPromises();
      expect(handleApiError).not.toHaveBeenCalled();
    });
  });
});
