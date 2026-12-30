import { computed, ref } from 'vue';
import { get } from '@vueuse/core';
import union from 'lodash/union';
import without from 'lodash/without';
import { useRoute, useRouter } from 'vue-router/composables';
import useMinimumKolibriVersion from 'kolibri/composables/useMinimumKolibriVersion';
import useUser from 'kolibri/composables/useUser';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import { KolibriStudioId } from '../constants';
import { currentDeviceData } from './currentDeviceData';

const { isMinimumKolibriVersion } = useMinimumKolibriVersion(0, 21);

const seedingBaseLanguages = ref(null);

export function setSeedingBaseLanguages(value) {
  seedingBaseLanguages.value = value;
}

const SEEDED_BASE_LANGUAGES = 'LEARN_SEEDED_BASE_LANGUAGES';

function getSeededBaseLanguages() {
  return JSON.parse(window.sessionStorage.getItem(SEEDED_BASE_LANGUAGES)) || [];
}

function setSeededBaseLanguages(values) {
  window.sessionStorage.setItem(SEEDED_BASE_LANGUAGES, JSON.stringify(values));
}

export function recordSeededBaseLanguages(value) {
  setSeededBaseLanguages(union(getSeededBaseLanguages(), [value]));
}

export function wasSeededBaseLanguages(value) {
  return getSeededBaseLanguages().includes(value);
}

export default function useLanguageFilter() {
  const route = useRoute();
  const router = useRouter();
  const { isUserLoggedIn } = useUser();
  const { languagePreference, storeLanguagePreference } = useLanguagePreference();
  const { instanceId, kolibriVersion } = currentDeviceData();

  const baseLanguages = computed(() => {
    const value = route.query.base_languages;
    if (typeof value === 'string') {
      return value;
    }
    return get(seedingBaseLanguages) ?? get(languagePreference);
  });

  function canFilterByBaseLanguage(device) {
    return (
      !device ||
      device.instance_id === KolibriStudioId ||
      isMinimumKolibriVersion(device.kolibri_version)
    );
  }

  function getBaseLanguageFilterParams(device) {
    const value = get(baseLanguages);
    return value && canFilterByBaseLanguage(device) ? { base_languages: value } : {};
  }

  function currentLibraryDevice() {
    return { instance_id: get(instanceId), kolibri_version: get(kolibriVersion) };
  }

  const baseLanguageFilterParams = computed(() => {
    if (!route.params.deviceId) {
      return getBaseLanguageFilterParams();
    }
    if (!get(instanceId)) {
      return {};
    }
    return getBaseLanguageFilterParams(currentLibraryDevice());
  });

  const canFilterCurrentLibrary = computed(
    () => !get(instanceId) || canFilterByBaseLanguage(currentLibraryDevice()),
  );

  function replaceRouteLanguages(value) {
    router
      .replace({
        name: route.name,
        params: route.params,
        query: { ...route.query, base_languages: value },
      })
      .catch(() => {});
  }

  function setLanguagePreference(value) {
    storeLanguagePreference(value);
    if (!get(isUserLoggedIn)) {
      setSeededBaseLanguages(without(getSeededBaseLanguages(), value));
    }
    replaceRouteLanguages(value);
  }

  return {
    baseLanguages,
    baseLanguageFilterParams,
    canFilterCurrentLibrary,
    getBaseLanguageFilterParams,
    setLanguagePreference,
    replaceRouteLanguages,
  };
}
