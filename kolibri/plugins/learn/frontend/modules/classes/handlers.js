import { handleApiError } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import samePageCheckGenerator from 'kolibri-common/utils/samePageCheckGenerator';
import { LearnerClassroomResource } from '../../apiResources';
import { ClassesPageNames } from '../../constants';

// Shows a list of all the Classrooms a Learner is enrolled in
export function showAllClassesPage(store, route) {
  pageLoading.value = true;
  const shouldResolve = samePageCheckGenerator(route);
  return LearnerClassroomResource.list()
    .then(classrooms => {
      if (!shouldResolve()) {
        return;
      }
      store.commit('SET_PAGE_NAME', ClassesPageNames.ALL_CLASSES);
      store.commit('classes/SET_LEARNER_CLASSROOMS', classrooms);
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
