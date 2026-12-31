import { ref } from 'vue';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';

/**
 * Loads the base languages of the library's resources.
 * @returns {import('vue').Ref<{id: string, lang_name: string}[]>} Empty until they load
 */
export default function useLibraryLanguages() {
  const libraryLanguages = ref([]);

  ContentNodeResource.list({ max_results: 1 }).then(({ labels }) => {
    libraryLanguages.value = labels.base_languages;
  });

  return libraryLanguages;
}
