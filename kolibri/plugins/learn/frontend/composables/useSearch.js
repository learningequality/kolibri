import { watch } from 'vue';
import { get } from '@vueuse/core';
import isEqual from 'lodash/isEqual';
import { useRoute } from 'vue-router/composables';
import useBaseSearch from 'kolibri-common/composables/useBaseSearch';
import { currentDeviceData } from './currentDeviceData';
import useContentNodeProgress from './useContentNodeProgress';
import useLanguageFilter from './useLanguageFilter';

const { fetchContentNodeProgress } = useContentNodeProgress();

/**
 * Learn's search, sent with the route's language preference.
 * @param {import('vue').Ref<?object>|null} descendant - Ref to the topic ContentNode whose
 * `tree_id`, `lft` and `rght` scope the search, or null to search the whole library.
 * @param {object} [options] - Search options.
 * @param {boolean} [options.announceResults] - Passed to useBaseSearch.
 * @returns {object} The useBaseSearch API.
 */
export default function (descendant, { announceResults } = {}) {
  const route = useRoute();
  const { baseurl } = currentDeviceData();
  const { baseLanguageFilterParams } = useLanguageFilter();
  const baseSearch = useBaseSearch({
    descendant,
    baseurl,
    filters: baseLanguageFilterParams,
    fetchContentNodeProgress,
    announceResults,
  });

  // useBaseSearch reruns a topic search itself when `descendant` loads; a peer's
  // `baseurl` resolves after setup, once its device record loads.
  const scope = descendant
    ? () => get(baseLanguageFilterParams)
    : () => [get(baseurl), get(baseLanguageFilterParams)];

  watch(
    scope,
    (newScope, oldScope) => {
      if (isEqual(newScope, oldScope)) {
        return;
      }
      if (route.params.deviceId && !get(baseurl)) {
        return;
      }
      if (descendant && !get(descendant)) {
        return;
      }
      baseSearch.search();
    },
    { immediate: !descendant },
  );

  return baseSearch;
}
