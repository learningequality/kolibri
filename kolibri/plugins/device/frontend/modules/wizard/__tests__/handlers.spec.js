import TaskResource from 'kolibri/apiResources/TaskResource';
import ContentNodeGranularResource from 'kolibri-common/apiResources/ContentNodeGranularResource';
import RemoteChannelResource from 'kolibri-common/apiResources/RemoteChannelResource';
import { TaskStatuses } from 'kolibri-common/utils/syncTaskUtils';
import ChannelResource from '../../../apiResources/deviceChannel';
import { ContentWizardErrors } from '../../../constants';
import makeStore from '../../../__tests__/utils/makeStore';
import { showSelectContentPage } from '../handlers';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/apiResources/TaskResource');
jest.mock('kolibri-common/apiResources/ContentNodeGranularResource');
jest.mock('kolibri-common/apiResources/RemoteChannelResource');
jest.mock('../../../apiResources/deviceChannel');

const CHANNEL = { id: 'channel_1', name: 'Channel One', root: 'channel_1_root', version: 2 };
const TASK_ID = 'task_1';

describe('showSelectContentPage', () => {
  let store;

  beforeEach(() => {
    store = makeStore();
    store.commit('manageContent/RESET_STATE');
    RemoteChannelResource.retrieve.mockResolvedValue(CHANNEL);
    ChannelResource.retrieve.mockRejectedValue(new Error('not on device'));
    ContentNodeGranularResource.retrieve.mockRejectedValue(new Error('not found'));
  });

  function loadPage() {
    return showSelectContentPage(store, { channel_id: CHANNEL.id });
  }

  it('reports the metadata download when its task fails', async () => {
    TaskResource.startTask.mockImplementation(() => {
      setTimeout(() =>
        store.commit('manageContent/SET_TASK_LIST', [{ id: TASK_ID, status: TaskStatuses.FAILED }]),
      );
      return Promise.resolve({ id: TASK_ID });
    });
    await loadPage();
    expect(store.state.manageContent.wizard.status).toBe(
      ContentWizardErrors.CHANNEL_METADATA_DOWNLOAD_ERROR,
    );
  });

  it('reports the metadata download when its task cannot start', async () => {
    TaskResource.startTask.mockRejectedValue(new Error('server error'));
    await loadPage();
    expect(store.state.manageContent.wizard.status).toBe(
      ContentWizardErrors.CHANNEL_METADATA_DOWNLOAD_ERROR,
    );
  });
});
