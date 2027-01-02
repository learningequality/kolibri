import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import store from '../../store';

export function generateResourceHandler(paramsToCheck) {
  return function resourceHandler(to, from) {
    const { params } = to;
    const fromParams = from.params;
    const setLoading = paramsToCheck.some(param => params[param] !== fromParams[param]);
    if (setLoading) {
      // Only set loading state if we are not switching between
      // different views of the same learner's exercise report.
      pageLoading.value = true;
    }
    showResourceView(params).then(() => {
      // Set not loading regardless, as we are now
      // ready to render.
      pageLoading.value = false;
    });
  };
}

export function showResourceView({ resourceId, exerciseId } = {}) {
  // Passed in exerciseId is the content_id of the contentNode
  // Map this to the id of the content node to do this fetch
  const content = store.state.classSummary.contentMap[resourceId || exerciseId];
  if (!content) {
    return Promise.resolve();
  }
  const nodeId = content.node_id;
  return ContentNodeResource.retrieve(nodeId, {
    params: { no_available_filtering: true },
  }).then(
    resource => {
      store.commit('resourceDetail/SET_STATE', {
        resource,
      });
    },
    error => {
      pageLoading.value = false;
      store.dispatch('handleCoachPageError', error);
    },
  );
}
