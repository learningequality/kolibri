import { computed } from 'vue';
import store from '../store';

const PARAM_TO_MAP = [
  ['learnerId', 'learnerMap'],
  ['lessonId', 'lessonMap'],
  ['quizId', 'examMap'],
  ['groupId', 'groupMap'],
  ['resourceId', 'contentMap'],
];

/**
 * Checks whether all record IDs present in `params` exist in `classSummary`.
 * Dispatches `handleError` if `classSummary` is loaded for `params.classId` and
 * any referenced record is missing.
 * @param {object} [params={}] - Route params containing optional record IDs.
 * @returns {boolean} True if all referenced records exist or classSummary is not yet loaded.
 */
export function checkClassSummaryRecords(params = {}) {
  const summary = store.state.classSummary;
  if (!summary || !summary.id || (params.classId && summary.id !== params.classId)) {
    return true;
  }
  for (const [param, mapKey] of PARAM_TO_MAP) {
    const id = params[param];
    if (id && !(summary[mapKey] && summary[mapKey][id])) {
      store.dispatch('handleError', `Missing ${param}: ${id}`);
      return false;
    }
  }
  return true;
}

export default function useClassSummary() {
  /**
   * Return array of learner names given a course session object.
   * @returns {Function} - Function that takes a course session object
   * and returns an array of learner names.
   */
  const getRecipientNamesForCourseSession = computed(() => {
    return store.getters['classSummary/getRecipientNamesForExam'];
  });

  const className = computed(() => store.state.classSummary.name);

  return {
    className,
    getRecipientNamesForCourseSession,
  };
}
