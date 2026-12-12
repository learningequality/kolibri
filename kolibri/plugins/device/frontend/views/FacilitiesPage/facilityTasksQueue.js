import TaskResource from 'kolibri/apiResources/TaskResource';
import { TaskStatuses, TaskTypes, taskDisplayStatus } from 'kolibri-common/utils/syncTaskUtils';

function isSyncTask(task) {
  return task.type === TaskTypes.SYNCDATAPORTAL || task.type === TaskTypes.SYNCPEERFULL;
}

function taskFacilityMatch(task, facility) {
  return task.facility_id === facility.id;
}

function isActiveTask(task) {
  // A schedule that has never run is not a task the user is watching — it
  // belongs on Manage sync schedule.
  return (
    task.repeat !== null ||
    task.status === TaskStatuses.RUNNING ||
    Boolean(task.last_finished_datetime)
  );
}

function syncHasFailed(syncTasks, facility, rejectedAt) {
  let lastFailed = rejectedAt || 0;
  let lastNotFailed = Date.parse(facility.last_successful_sync) || 0;
  for (const task of syncTasks) {
    const status = taskDisplayStatus(task);
    if (task.last_finished_datetime && status !== TaskStatuses.CANCELED) {
      const finished = Date.parse(task.last_finished_datetime);
      if (status === TaskStatuses.FAILED) {
        lastFailed = Math.max(lastFailed, finished);
      } else {
        lastNotFailed = Math.max(lastNotFailed, finished);
      }
    }
  }
  return lastFailed > lastNotFailed;
}

export default {
  data() {
    return {
      facilityTasks: [],
      isPolling: true,
    };
  },
  methods: {
    pollFacilityTasks() {
      TaskResource.list({ queue: 'facility_task' }).then(tasks => {
        this.facilityTasks = tasks;
        if (this.isPolling) {
          this.pollTimeout = setTimeout(() => {
            return this.pollFacilityTasks();
          }, 2000);
        }
      });
    },
    clearCompletedFacilityTasks() {
      return TaskResource.clearAll('facility_task');
    },
  },
  beforeMount() {
    this.pollFacilityTasks();
  },
  beforeDestroy() {
    this.isPolling = false;
    clearTimeout(this.pollTimeout);
  },
  computed: {
    activeFacilityTasks() {
      return this.facilityTasks.filter(isActiveTask);
    },
    facilityIsSyncing() {
      return facility =>
        this.facilityTasks.some(
          task =>
            isSyncTask(task) &&
            task.status === TaskStatuses.RUNNING &&
            taskFacilityMatch(task, facility),
        );
    },
    facilitySyncHasFailed() {
      return (facility, rejectedAt) =>
        syncHasFailed(
          this.facilityTasks.filter(task => isSyncTask(task) && taskFacilityMatch(task, facility)),
          facility,
          rejectedAt,
        );
    },
    facilityIsDeleting() {
      return function isDeleting(facility) {
        return Boolean(
          this.facilityTasks.find(
            task =>
              task.type === TaskTypes.DELETEFACILITY &&
              taskFacilityMatch(task, facility) &&
              !task.clearable,
          ),
        );
      };
    },
  },
};
