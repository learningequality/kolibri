import logger from 'kolibri-logging';
import TaskResource from 'kolibri/apiResources/TaskResource';
import { currentLanguage } from 'kolibri/utils/i18n';
import { TaskStatuses, TaskTypes } from 'kolibri-common/utils/syncTaskUtils';
import { handleApiError } from 'kolibri/utils/appError';

const logging = logger.getLogger(__filename);

function startImportUsers(store, file, filename, deleting, validate, commitStart) {
  if (store.getters.importingOrValidating) {
    return;
  }
  const params = {
    facility: store.rootGetters.activeFacilityId,
    type: TaskTypes.IMPORTUSERSFROMCSV,
    delete: deleting,
    dryrun: validate,
    locale: currentLanguage,
  };
  if (file) {
    params.csvfile = file;
  } else if (filename) {
    params.csvfilename = filename;
  }
  store.commit('SET_START_FAILED', false);
  return TaskResource.startTask(params, true)
    .then(task => {
      store.commit(commitStart, task);
      return task.id;
    })
    .catch(error => {
      logging.error('Could not start the user CSV import: ', error);
      store.commit('SET_START_FAILED', true);
    });
}

function startValidating(store, payload) {
  store.commit('SET_DELETE_USERS', payload.deleteUsers);
  return startImportUsers(
    store,
    payload.file,
    null,
    payload.deleteUsers,
    true,
    'START_VALIDATE_USERS',
  );
}
function startSavingUsers(store) {
  return startImportUsers(
    store,
    null,
    store.getters.filename,
    store.getters.deleteUsers,
    false,
    'START_SAVE_USERS',
  );
}

function checkTaskStatus(store, newTasks, taskType, taskId, commitFinish) {
  // if task job has already been fetched, just continually check if its completed
  if (taskId) {
    const task = newTasks.find(task => task.id === taskId);

    if (task && task.status === TaskStatuses.COMPLETED) {
      store.commit(commitFinish, task);
    } else if (task && task.status === TaskStatuses.FAILED) {
      if (typeof task.extra_metadata.overall_error === 'undefined') {
        handleApiError({ error: task.traceback });
      }

      store.commit('SET_FAILED', task);
    }
  } else {
    const running = newTasks.filter(task => {
      return (
        task.type === taskType &&
        task.status !== TaskStatuses.COMPLETED &&
        task.status !== TaskStatuses.FAILED
      );
    });
    if (running.length > 0) {
      const task = running[0];
      if (task.kwargs.dryrun) {
        store.commit('START_VALIDATE_USERS', task);
      } else {
        store.commit('START_SAVE_USERS', task);
      }
    }
  }
}

function refreshTaskList(store) {
  return TaskResource.list()
    .then(data => {
      checkTaskStatus(
        store,
        data,
        TaskTypes.IMPORTUSERSFROMCSV,
        store.getters.taskId,
        'SET_FINISHED_IMPORT_USERS',
      );
    })
    .catch(error => {
      logging.error('There was an error while fetching the task list: ', error);
    });
}

export default {
  refreshTaskList,
  startValidating,
  startSavingUsers,
};
