import { handleApiError } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import samePageCheckGenerator from 'kolibri-common/utils/samePageCheckGenerator';
import useLearnerResources from '../../composables/useLearnerResources';
import { ClassesPageNames } from '../../constants';

const { fetchClass } = useLearnerResources();

// For a given Classroom, shows a list of all Exams and Lessons assigned to the Learner
export function showClassAssignmentsPage(store, classId, route) {
  pageLoading.value = true;
  const shouldResolve = samePageCheckGenerator(route);
  return fetchClass({ classId })
    .then(() => {
      if (!shouldResolve()) {
        return;
      }
      store.commit('SET_PAGE_NAME', ClassesPageNames.CLASS_ASSIGNMENTS);
      pageLoading.value = false;
    })
    .catch(error => {
      if (!shouldResolve()) {
        return;
      }
      pageLoading.value = false;
      handleApiError({ error, reloadOnReconnect: true, shouldThrow: false });
    });
}
