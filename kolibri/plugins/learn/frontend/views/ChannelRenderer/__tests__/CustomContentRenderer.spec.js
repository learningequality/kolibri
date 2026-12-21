import { h, ref } from 'vue';
import VueRouter from 'vue-router';
import { fireEvent, render, screen, waitFor } from '@testing-library/vue';
import pluginData from 'kolibri-plugin-data';
import coreApp from 'kolibri';
import client from 'kolibri/client';
import { error as appError } from 'kolibri/utils/appError';
import ContentViewer from 'kolibri/components/internal/ContentViewer';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import useContentViewer from 'kolibri/composables/useContentViewer';
import { PageNames } from '../../../constants';
import CustomContentRenderer from '../CustomContentRenderer';

jest.mock('kolibri', () => ({
  __esModule: true,
  default: {
    presetViewerComponent: jest.fn(),
    elementViewerComponent: jest.fn(() => null),
  },
}));
jest.mock('kolibri/client');

const CONTENT_NODE_URL = '/api/content/contentnode/';
const TRACK_PROGRESS_URL = '/api/logger/trackprogress/';
const OPEN_TOPIC = 'Open topic';
const OPEN_FIRST_RESOURCE = 'Open first resource';
const OPEN_SECOND_RESOURCE = 'Open second resource';
const REPORT_HANDLER_ERROR = 'Report handler error';
const REPORT_LOADING_ERROR = 'Report loading error';
const START_TRACKING = 'Start tracking';
const FINISH_LOADING = 'Finish loading';
const THROW_ERROR = 'Throw error';

const TOPIC = {
  id: 'custom-topic',
  title: 'Custom topic',
  kind: 'topic',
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
const SUBTOPIC = { id: 'subtopic', kind: 'topic' };
const OTHER_TOPIC = { ...TOPIC, id: 'other-topic', title: 'Other topic' };
const RESOURCE = {
  id: 'first-resource',
  content_id: 'first-content',
  channel_id: 'channel-id',
  title: 'First resource',
  kind: 'html5',
  files: TOPIC.files,
};
const NEXT_RESOURCE = {
  ...RESOURCE,
  id: 'second-resource',
  content_id: 'second-content',
  title: 'Second resource',
};

const RegisteredViewer = {
  setup(props, context) {
    const { contentNode, reportError, reportLoadingError } = useContentViewer(context);
    const loadedNodeId = contentNode.value.id;
    const thrown = ref(false);
    const navigateTo = node => context.emit('navigateTo', { nodeId: node.id, contentNode: node });
    const actions = {
      [OPEN_TOPIC]: () => navigateTo(SUBTOPIC),
      [OPEN_FIRST_RESOURCE]: () => navigateTo(RESOURCE),
      [OPEN_SECOND_RESOURCE]: () => navigateTo(NEXT_RESOURCE),
      [REPORT_HANDLER_ERROR]: () => reportError({ error: 'HANDLER_ERROR' }),
      [REPORT_LOADING_ERROR]: () => reportLoadingError('Could not load the file'),
      [START_TRACKING]: () => context.emit('startTracking'),
      [FINISH_LOADING]: () => context.emit('loaded'),
      [THROW_ERROR]: () => {
        thrown.value = true;
      },
    };
    return () => {
      if (thrown.value) {
        throw new Error('Renderer failed');
      }
      return h('section', [
        h('h2', contentNode.value.title),
        h('p', { attrs: { 'data-testid': 'loaded-node' } }, loadedNodeId),
        ...(contentNode.value.kind === 'topic'
          ? Object.entries(actions).map(([label, action]) =>
              h('button', { on: { click: action } }, label),
            )
          : []),
      ]);
    };
  },
};

function renderWithViewer(component, options) {
  return render(component, options, localVue => {
    localVue.component('ContentViewer', ContentViewer);
  });
}

async function renderChannel(params = {}) {
  const router = new VueRouter({
    mode: 'abstract',
    routes: [{ name: PageNames.TOPICS_TOPIC, path: '/topics/:deviceId?/t/:id' }],
  });
  await router.push({ name: PageNames.TOPICS_TOPIC, params: { ...params, id: TOPIC.id } });
  const rendered = renderWithViewer(CustomContentRenderer, {
    props: { topic: TOPIC },
    routes: router,
  });
  return { router, ...rendered };
}

describe('CustomContentRenderer', () => {
  beforeAll(() => {
    pluginData.urls = {
      urls: {
        'kolibri:core:contentnode_detail': [[`${CONTENT_NODE_URL.slice(1)}%(pk)s/`, ['pk']]],
        'kolibri:core:trackprogress_list': [[TRACK_PROGRESS_URL.slice(1), []]],
      },
    };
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

  it('renders the registered viewer for the topic', async () => {
    await renderChannel();

    expect(screen.getByRole('heading', { name: TOPIC.title })).toBeInTheDocument();
  });

  it('navigates to a topic with a backlink to the custom channel', async () => {
    const { router } = await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: OPEN_TOPIC }));

    await waitFor(() => {
      expect(router.currentRoute).toMatchObject({
        name: PageNames.TOPICS_TOPIC,
        params: { id: SUBTOPIC.id },
        query: {
          prevName: PageNames.TOPICS_TOPIC,
          prevParams: encodeURI(JSON.stringify({ id: TOPIC.id })),
        },
      });
    });
  });

  it('navigates to a topic on the device being browsed', async () => {
    const deviceId = 'peer-device';
    const { router } = await renderChannel({ deviceId });

    await fireEvent.click(screen.getByRole('button', { name: OPEN_TOPIC }));

    await waitFor(() => {
      expect(router.currentRoute.params).toEqual({ deviceId, id: SUBTOPIC.id });
    });
    expect(client).not.toHaveBeenCalledWith(expect.objectContaining({ method: 'GET' }));
  });

  it('opens a resource in an overlay and replaces it on the next navigation', async () => {
    const { router } = await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: OPEN_FIRST_RESOURCE }));
    expect(await screen.findByRole('heading', { name: RESOURCE.title })).toBeInTheDocument();

    await fireEvent.click(screen.getByRole('button', { name: OPEN_SECOND_RESOURCE }));
    expect(await screen.findByRole('heading', { name: NEXT_RESOURCE.title })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: RESOURCE.title })).not.toBeInTheDocument();
    expect(screen.getAllByTestId('loaded-node').map(node => node.textContent)).toEqual([
      TOPIC.id,
      NEXT_RESOURCE.id,
    ]);
    expect(router.currentRoute.query).toEqual({});
  });

  it('opens a resource from a device being browsed without looking it up locally', async () => {
    await renderChannel({ deviceId: 'peer-device' });

    await fireEvent.click(screen.getByRole('button', { name: OPEN_FIRST_RESOURCE }));

    expect(await screen.findByRole('heading', { name: RESOURCE.title })).toBeInTheDocument();
    expect(client).not.toHaveBeenCalledWith(
      expect.objectContaining({ url: `${CONTENT_NODE_URL}${RESOURCE.id}/` }),
    );
    expect(appError.value).toBeNull();
  });

  it('loads the content of a new topic rather than keeping the first', async () => {
    const { updateProps } = await renderChannel();
    expect(screen.getByTestId('loaded-node')).toHaveTextContent(TOPIC.id);

    await updateProps({ topic: OTHER_TOPIC });

    expect(screen.getByTestId('loaded-node')).toHaveTextContent(OTHER_TOPIC.id);
  });

  it('closes the open resource when the topic changes', async () => {
    const { updateProps } = await renderChannel();
    await fireEvent.click(screen.getByRole('button', { name: OPEN_FIRST_RESOURCE }));
    await screen.findByRole('heading', { name: RESOURCE.title });

    await updateProps({ topic: OTHER_TOPIC });

    expect(screen.queryByRole('heading', { name: RESOURCE.title })).not.toBeInTheDocument();
  });

  it('shows an alert for a loading error before the viewer starts', async () => {
    await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: REPORT_LOADING_ERROR }));

    expect(screen.getByRole('alert')).toHaveTextContent('Kolibri is unable to load this channel');
  });

  it('does not show an alert for a handler error after the channel has loaded', async () => {
    await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: START_TRACKING }));
    await fireEvent.click(screen.getByRole('button', { name: FINISH_LOADING }));
    await fireEvent.click(screen.getByRole('button', { name: REPORT_HANDLER_ERROR }));

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows only the content viewer error for an error it catches', async () => {
    const consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
    await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: THROW_ERROR }));

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Kolibri is unable to render this resource',
    );
    consoleError.mockRestore();
  });

  it('reports a handler error', async () => {
    await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: REPORT_HANDLER_ERROR }));

    expect(screen.getByRole('alert')).toHaveTextContent('Kolibri is unable to load this channel');
  });

  it('shows an alert for a loading error after the viewer starts', async () => {
    await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: START_TRACKING }));
    await fireEvent.click(screen.getByRole('button', { name: REPORT_LOADING_ERROR }));

    expect(screen.getByRole('alert')).toHaveTextContent('Kolibri is unable to load this channel');
  });

  it('resets the channel alert when the topic changes', async () => {
    const { updateProps } = await renderChannel();

    await fireEvent.click(screen.getByRole('button', { name: REPORT_LOADING_ERROR }));
    await updateProps({ topic: OTHER_TOPIC });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    await fireEvent.click(screen.getByRole('button', { name: FINISH_LOADING }));
    await updateProps({ topic: TOPIC });
    await fireEvent.click(screen.getByRole('button', { name: REPORT_HANDLER_ERROR }));

    expect(screen.getByRole('alert')).toHaveTextContent('Kolibri is unable to load this channel');
  });

  it('shows the content viewer error when no viewer is registered', async () => {
    coreApp.presetViewerComponent.mockReturnValue(null);

    await renderChannel();

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Kolibri is unable to render this resource',
    );
  });
});
