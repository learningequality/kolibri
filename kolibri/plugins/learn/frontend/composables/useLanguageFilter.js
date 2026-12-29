import { computed, ref } from 'vue';
import { get } from '@vueuse/core';
import { useRoute, useRouter } from 'vue-router/composables';
import useMinimumKolibriVersion from 'kolibri/composables/useMinimumKolibriVersion';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import { KolibriStudioId } from '../constants';
import { currentDeviceData } from './currentDeviceData';

const { isMinimumKolibriVersion } = useMinimumKolibriVersion(0, 21);

const seedingBaseLanguages = ref(null);

export function setSeedingBaseLanguages(value) {
  seedingBaseLanguages.value = value;
}

export default function useLanguageFilter() {
  const route = useRoute();
  const router = useRouter();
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

  const baseLanguageFilterParams = computed(() => {
    if (!route.params.deviceId) {
      return getBaseLanguageFilterParams();
    }
    if (!get(instanceId)) {
      return {};
    }
    return getBaseLanguageFilterParams({
      instance_id: get(instanceId),
      kolibri_version: get(kolibriVersion),
    });
  });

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
    replaceRouteLanguages(value);
  }

  return {
    baseLanguages,
    baseLanguageFilterParams,
    getBaseLanguageFilterParams,
    setLanguagePreference,
    replaceRouteLanguages,
  };
}
