import Vuex from 'vuex';
import TaskResource from 'kolibri/apiResources/TaskResource';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import { CSVImportStatuses } from '../../../constants';
import importCSV from '../index';

jest.mock('kolibri/apiResources/TaskResource', () => ({
  list: jest.fn(),
  clear: jest.fn(),
}));

describe('adopting a running CSV import task', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it.each([
    ['actual import', false, CSVImportStatuses.SAVING, CSVImportStatuses.FINISHED],
    ['dry-run validation', true, CSVImportStatuses.VALIDATING, CSVImportStatuses.VALIDATED],
  ])('restores the running and completed states for %s', async (_, dryrun, running, finished) => {
    const store = new Vuex.Store({ modules: { importCSV } });
    store.commit('importCSV/RESET_STATE');
    const task = {
      id: 'csv-import-task',
      type: TaskTypes.IMPORTUSERSFROMCSV,
      status: TaskStatuses.RUNNING,
      kwargs: { dryrun },
      extra_metadata: {
        filename: 'users.csv',
        users: { created: 4000, updated: 0, deleted: 0 },
        classes: { created: 0, updated: 0, cleared: 0 },
        per_line_errors: [],
        overall_error: [],
      },
    };
    TaskResource.list.mockResolvedValueOnce([task]);

    await store.dispatch('importCSV/refreshTaskList');

    expect(store.state.importCSV.status).toBe(running);
    expect(store.state.importCSV.taskId).toBe(task.id);

    TaskResource.list.mockResolvedValueOnce([{ ...task, status: TaskStatuses.COMPLETED }]);

    await store.dispatch('importCSV/refreshTaskList');

    expect(store.state.importCSV.status).toBe(finished);
    expect(store.state.importCSV.users_report).toEqual(task.extra_metadata.users);
  });
});
