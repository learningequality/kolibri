import { h } from 'vue';
import Vuex from 'vuex';
import { fireEvent, render, screen, waitFor } from '@testing-library/vue';
import pluginData from 'kolibri-plugin-data';
import coreApp from 'kolibri';
import client from 'kolibri/client';
import router from 'kolibri/router';
import { error as appError } from 'kolibri/utils/appError';
import ContentViewer from 'kolibri/components/internal/ContentViewer';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { PageNames } from '../../constants';
import ContentPage from '../ContentPage';

jest.mock('kolibri', () => ({
  __esModule: true,
  default: {
    presetViewerComponent: jest.fn(),
    elementViewerComponent: jest.fn(() => null),
  },
}));
jest.mock('kolibri/client');
jest.mock('kolibri/composables/useUser');

const CONTENT_NODE_URL = '/api/content/contentnode/';
const TRACK_PROGRESS_URL = '/api/logger/trackprogress/';
const DEVICE_ID = 'peer-device';
const OPEN_TARGET = 'Open target';

const CONTENT = {
  id: 'html5-node',
  content_id: 'html5-content',
  channel_id: 'channel-id',
  title: 'HTML5 app',
  kind: 'html5',
  ancestors: [],
  files: [
    {
      id: 'zip-file',
      preset: 'html5_zip',
      extension: 'zip',
      checksum: 'abc123',
      storage_url: '/content/storage/a/b/abc123.zip',
      file_size: 100,
      available: true,
      supplementary: false,
      thumbnail: false,
    },
  ],
};
const TARGET = { id: 'peer-resource', kind: 'video', is_leaf: true };

const RegisteredViewer = {
  setup(props, context) {
    return () =>
      h(
        'button',
        {
          on: {
            click: () => context.emit('navigateTo', { nodeId: TARGET.id, contentNode: TARGET }),
          },
        },
        OPEN_TARGET,
      );
  },
};

describe('ContentPage', () => {
  beforeAll(() => {
    pluginData.urls = {
      urls: {
        'kolibri:core:contentnode_detail': [[`${CONTENT_NODE_URL.slice(1)}%(pk)s/`, ['pk']]],
        'kolibri:core:trackprogress_list': [[TRACK_PROGRESS_URL.slice(1), []]],
      },
    };
    router.initRoutes([
      { name: PageNames.TOPICS_CONTENT, path: '/topics/:deviceId?/c/:id' },
      { name: PageNames.TOPICS_TOPIC, path: '/topics/:deviceId?/t/:id' },
    ]);
  });

  beforeEach(() => {
    coreApp.presetViewerComponent.mockImplementation(preset =>
      preset === 'html5_zip' ? RegisteredViewer : null,
    );
    client.mockImplementation(({ method, url }) => {
      if (method === 'POST' && url === TRACK_PROGRESS_URL) {
        return Promise.resolve({ data: { progress: 0, time_spent: 0 } });
      }
      return Promise.reject({ message: 'Not found', response: { status: 404 } });
    });
  });

  afterEach(() => {
    appError.value = null;
    ContentNodeResource.cache = {};
  });

  it('opens a node from the device being browsed without looking it up locally', async () => {
    await router.push({
      name: PageNames.TOPICS_CONTENT,
      params: { deviceId: DEVICE_ID, id: CONTENT.id },
    });
    const store = new Vuex.Store({
      state: { showCompleteContentModal: false },
      mutations: { SET_SHOW_COMPLETE_CONTENT_MODAL() {} },
    });
    render(
      ContentPage,
      { props: { content: CONTENT }, store, routes: router._vueRouter },
      localVue => {
        localVue.component('ContentViewer', ContentViewer);
      },
    );

    await fireEvent.click(await screen.findByRole('button', { name: OPEN_TARGET }));

    await waitFor(() => {
      expect(router.currentRoute).toMatchObject({
        name: PageNames.TOPICS_CONTENT,
        params: { deviceId: DEVICE_ID, id: TARGET.id },
      });
    });
    expect(client).not.toHaveBeenCalledWith(
      expect.objectContaining({ url: `${CONTENT_NODE_URL}${TARGET.id}/` }),
    );
    expect(appError.value).toBeNull();
    await expect(
      ContentNodeResource.retrieve(TARGET.id, { params: { baseurl: 'http://peer.local/' } }),
    ).resolves.toMatchObject(TARGET);
  });
});
