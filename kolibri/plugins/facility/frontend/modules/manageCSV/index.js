import { set } from 'vue';
import { CSVGenerationStatuses } from '../../constants';
import actions from './actions';

function defaultState() {
  return {
    summaryLogStatus: CSVGenerationStatuses.NO_LOGS_CREATED,
    summaryTaskId: '',
    summaryDateCreated: null,
    summaryLogRequest: null,
    summaryLogError: null,
    sessionLogStatus: CSVGenerationStatuses.NO_LOGS_CREATED,
    sessionTaskId: '',
    sessionDateCreated: null,
    sessionLogRequest: null,
    sessionLogError: null,
    firstLogDate: null,
    facilities: [],
    facilityTaskId: '',
    exportUsersTaskId: '',
    exportUsersStarting: false,
    exportUsersDateCreated: null,
    exportUsersError: null,
    exportUsersCompleted: false,
  };
}

export default {
  namespaced: true,
  state: defaultState(),
  getters: {
    inSummaryCSVCreation(state) {
      return state.summaryLogStatus === CSVGenerationStatuses.GENERATING;
    },
    inSessionCSVCreation(state) {
      return state.sessionLogStatus === CSVGenerationStatuses.GENERATING;
    },
    noSummaryLogs(state) {
      return state.summaryLogStatus === CSVGenerationStatuses.NO_LOGS_CREATED;
    },
    noSessionLogs(state) {
      return state.sessionLogStatus === CSVGenerationStatuses.NO_LOGS_CREATED;
    },
    summaryTaskId(state) {
      return state.summaryTaskId;
    },
    sessionTaskId(state) {
      return state.sessionTaskId;
    },
    availableSessionCSVLog(state) {
      return state.sessionLogStatus === CSVGenerationStatuses.AVAILABLE;
    },
    availableSummaryCSVLog(state) {
      return state.summaryLogStatus === CSVGenerationStatuses.AVAILABLE;
    },
    exportingUsers(state) {
      return Boolean(state.exportUsersTaskId);
    },
    exported(state) {
      return state.exportUsersDateCreated !== null;
    },
    summaryLogRequest(state) {
      return state.summaryLogRequest;
    },
    sessionLogRequest(state) {
      return state.sessionLogRequest;
    },
    firstLogDate(state) {
      return state.firstLogDate;
    },
  },
  mutations: {
    SET_STATE(state, payload) {
      Object.assign(state, payload);
    },
    RESET_STATE(state) {
      Object.assign(state, defaultState());
    },
    /*State for CSV tasks*/
    START_SUMMARY_CSV_EXPORT(state, payload) {
      state.summaryLogStatus = CSVGenerationStatuses.GENERATING;
      state.summaryTaskId = payload.id;
      state.summaryLogError = null;
    },
    START_SESSION_CSV_EXPORT(state, payload) {
      state.sessionLogStatus = CSVGenerationStatuses.GENERATING;
      state.sessionTaskId = payload.id;
      state.sessionLogError = null;
    },
    SET_FINISHED_SUMMARY_CSV_CREATION(state, payload) {
      state.summaryLogStatus = CSVGenerationStatuses.AVAILABLE;
      state.summaryTaskId = '';
      state.summaryDateCreated = payload;
    },
    SET_FINISHED_SESSION_CSV_CREATION(state, payload) {
      state.sessionLogStatus = CSVGenerationStatuses.AVAILABLE;
      state.sessionTaskId = '';
      state.sessionDateCreated = payload;
    },
    SET_FAILED_SUMMARY_CSV_CREATION(state, error) {
      state.summaryLogStatus = state.summaryDateCreated
        ? CSVGenerationStatuses.AVAILABLE
        : CSVGenerationStatuses.NO_LOGS_CREATED;
      state.summaryTaskId = '';
      state.summaryLogError = error;
    },
    SET_FAILED_SESSION_CSV_CREATION(state, error) {
      state.sessionLogStatus = state.sessionDateCreated
        ? CSVGenerationStatuses.AVAILABLE
        : CSVGenerationStatuses.NO_LOGS_CREATED;
      state.sessionTaskId = '';
      state.sessionLogError = error;
    },
    /*State for sync tasks*/
    SET_REGISTERED(state, facility) {
      const match = state.facilities.find(f => f.id === facility.id);
      if (match) {
        set(match.dataset, 'registered', true);
      }
    },
    /*State for export users tasks*/
    SET_EXPORT_USERS_STARTING(state, starting) {
      state.exportUsersStarting = starting;
    },
    START_EXPORT_USERS(state, payload) {
      state.exportUsersTaskId = payload.id;
      state.exportUsersError = null;
      state.exportUsersCompleted = false;
    },
    SET_EXPORT_USERS_DATE_CREATED(state, dateCreated) {
      state.exportUsersDateCreated = dateCreated;
    },
    SET_FINISH_EXPORT_USERS(state, dateCreated) {
      state.exportUsersCompleted = true;
      state.exportUsersDateCreated = dateCreated;
      state.exportUsersTaskId = '';
    },
    SET_FAILED_EXPORT_USERS(state, error) {
      state.exportUsersTaskId = '';
      state.exportUsersError = error;
    },
    /*State for First Log Date*/
    SET_FIRST_LOG_DATE(state, payload) {
      state.firstLogDate = payload;
    },
    /*State for Log Request*/
    SET_SESSION_LOG_REQUEST(state, payload) {
      state.sessionLogRequest = payload;
    },
    SET_SUMMARY_LOG_REQUEST(state, payload) {
      state.summaryLogRequest = payload;
    },
  },
  actions,
};
