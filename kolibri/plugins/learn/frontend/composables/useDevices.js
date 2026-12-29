/**
 * A composable function containing logic related to channels
 */

import { computed, ref, onBeforeUnmount, watch } from 'vue';
import isEmpty from 'lodash/isEmpty';
import omit from 'lodash/omit';
import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
import RemoteChannelResource from 'kolibri-common/apiResources/RemoteChannelResource';
import { get, set, useTimeoutPoll } from '@vueuse/core';
import useMinimumKolibriVersion from 'kolibri/composables/useMinimumKolibriVersion';
import useUser from 'kolibri/composables/useUser';
import { localeCompare } from 'kolibri/utils/i18n';
import useChannels from 'kolibri-common/composables/useChannels';
import plugin_data from 'kolibri-plugin-data';
import logger from 'kolibri-logging';
import { KolibriStudioId } from '../constants';
import { learnStrings } from '../views/commonLearnStrings';
import { currentDevice, currentDeviceData } from './currentDeviceData';
import useLanguageFilter from './useLanguageFilter';

const { kolibriLibrary$ } = learnStrings;

const logging = logger.getLogger(__filename);

const UNDETERMINED = null;

const KolibriStudioDeviceData = {
  ...plugin_data.studioDevice,
  id: KolibriStudioId,
  get device_name() {
    return kolibriLibrary$();
  },
};

const { isMinimumKolibriVersion } = useMinimumKolibriVersion(0, 16, 0);

const { isLearnerOnlyImport, canManageContent, isUserLoggedIn, hasRole } = useUser();

function canAccessStudio() {
  return !get(isLearnerOnlyImport) && get(canManageContent);
}

function fetchDevices() {
  return Promise.all([
    canAccessStudio() ? RemoteChannelResource.getKolibriStudioStatus() : Promise.resolve(null),
    NetworkLocationResource.list(),
  ]).then(([studio, devices]) => {
    if (canAccessStudio()) {
      devices = devices.filter(device => isMinimumKolibriVersion(device.kolibri_version));
      if (studio.available && isMinimumKolibriVersion(studio.kolibri_version || '0.15.0')) {
        return [
          {
            ...studio,
            ...KolibriStudioDeviceData,
          },
          ...devices,
        ];
      }
    }
    return devices;
  });
}

export const StudioNotAllowedError = 'Cannot access Kolibri Studio';

let currentDeviceRequestId = 0;

export function setCurrentDevice(id) {
  const requestId = ++currentDeviceRequestId;
  if (id === KolibriStudioId) {
    if (!canAccessStudio()) {
      return Promise.reject(StudioNotAllowedError);
    }
    set(currentDevice, KolibriStudioDeviceData);
    return Promise.resolve(KolibriStudioDeviceData);
  }
  return NetworkLocationResource.retrieve(id).then(device => {
    if (requestId === currentDeviceRequestId) {
      set(currentDevice, device);
    }
    return device;
  });
}

export default function useDevices() {
  const { fetchChannels } = useChannels();
  const networkDevices = ref({});
  const isLoading = ref(false);
  const { instanceId, baseurl, deviceName } = currentDeviceData();

  const deviceChannelsMap = ref({});
  const devicesEmptiedByLanguageFilter = ref({});
  const isAwaitingDevices = ref(true);
  const unansweredRequests = ref({});

  function requestDeviceChannels(device, languageFilterParams, readAnswer) {
    const id = device.instance_id;
    const request = Symbol(id);
    set(unansweredRequests, { ...get(unansweredRequests), [id]: request });
    fetchChannels({
      baseurl: device.base_url,
      include_coach_content: get(hasRole),
      ...languageFilterParams,
    })
      .then(readAnswer)
      .catch(error => {
        // If we fail to fetch channels, set the channels to an empty array
        // to avoid repeatedly polling devices that are returning an error
        // code.
        logging.warn(`Failed to fetch channels of device ${id}`, error);
        return { channels: [], isEmptiedByLanguageFilter: false };
      })
      .then(({ channels, isEmptiedByLanguageFilter }) => {
        if (get(unansweredRequests)[id] !== request) {
          return;
        }
        set(unansweredRequests, omit(get(unansweredRequests), id));
        set(deviceChannelsMap, { ...get(deviceChannelsMap), [id]: channels });
        set(devicesEmptiedByLanguageFilter, {
          ...get(devicesEmptiedByLanguageFilter),
          [id]: isEmptiedByLanguageFilter,
        });
      });
  }

  function fetchDeviceChannels(device, getBaseLanguageFilterParams) {
    const languageFilterParams = getBaseLanguageFilterParams(device);
    requestDeviceChannels(device, languageFilterParams, channels => ({
      channels,
      isEmptiedByLanguageFilter:
        channels.length || isEmpty(languageFilterParams) ? false : UNDETERMINED,
    }));
  }

  function checkDeviceWithoutLanguageFilter(device) {
    requestDeviceChannels(device, {}, channels => ({
      channels: [],
      isEmptiedByLanguageFilter: channels.length > 0,
    }));
  }

  function loadDeviceChannels(getBaseLanguageFilterParams) {
    // Clear out the device channels map when data refreshes
    // to remove stale channel fetches.
    const newDeviceChannelsMap = {};
    for (const currentDevice of Object.values(networkDevices.value)) {
      if (get(deviceChannelsMap)[currentDevice.instance_id]) {
        newDeviceChannelsMap[currentDevice.instance_id] =
          get(deviceChannelsMap)[currentDevice.instance_id];
      } else if (!get(unansweredRequests)[currentDevice.instance_id]) {
        fetchDeviceChannels(currentDevice, getBaseLanguageFilterParams);
      }
    }
    set(deviceChannelsMap, newDeviceChannelsMap);
  }

  function reloadDeviceChannels(getBaseLanguageFilterParams) {
    set(unansweredRequests, {});
    for (const device of Object.values(get(networkDevices))) {
      fetchDeviceChannels(device, getBaseLanguageFilterParams);
    }
  }

  async function setNetworkDevices() {
    isLoading.value = true;
    try {
      const newNetworkDevices = {};
      const devices = await fetchDevices();
      for (const device of devices) {
        if (device['available']) {
          newNetworkDevices[device.instance_id] = device;
        }
      }
      networkDevices.value = newNetworkDevices;
    } catch (error) {
      logging.warn('Failed to fetch the device list', error);
      // useTimeoutPoll schedules its next run only once this callback resolves.
      isAwaitingDevices.value = false;
    } finally {
      isLoading.value = false;
    }
  }

  // Start polling
  if (get(isUserLoggedIn)) {
    const fetch = useTimeoutPoll(setNetworkDevices, 5000, { immediate: true });
    // Stop polling
    onBeforeUnmount(() => {
      fetch.pause();
    });
  }

  function keepDeviceChannelsUpdated() {
    if (get(isUserLoggedIn)) {
      const { baseLanguages, getBaseLanguageFilterParams } = useLanguageFilter();
      loadDeviceChannels(getBaseLanguageFilterParams);
      watch(networkDevices, () => {
        loadDeviceChannels(getBaseLanguageFilterParams);
        isAwaitingDevices.value = false;
      });
      watch(baseLanguages, () => reloadDeviceChannels(getBaseLanguageFilterParams));
      watch(devicesToCheckWithoutLanguageFilter, devices =>
        devices.forEach(checkDeviceWithoutLanguageFilter),
      );
      onBeforeUnmount(() => set(unansweredRequests, {}));
    }
  }

  const networkDevicesWithChannels = computed(() => {
    return Object.values(get(networkDevices))
      .filter(device => get(deviceChannelsMap)[device.instance_id]?.length > 0)
      .sort((a, b) => {
        if (a.instance_id === KolibriStudioId) {
          return -1;
        }
        if (b.instance_id === KolibriStudioId) {
          return 1;
        }
        return localeCompare(a.device_name, b.device_name);
      });
  });

  const isAwaitingChannels = computed(
    () =>
      get(isAwaitingDevices) ||
      Object.keys(get(networkDevices)).some(
        id => get(unansweredRequests)[id] || !get(deviceChannelsMap)[id],
      ),
  );

  const isAnyDeviceEmptiedByLanguageFilter = computed(() =>
    Object.keys(get(networkDevices)).some(id => get(devicesEmptiedByLanguageFilter)[id]),
  );

  const devicesToCheckWithoutLanguageFilter = computed(() => {
    if (
      get(networkDevicesWithChannels).length ||
      get(isAwaitingChannels) ||
      get(isAnyDeviceEmptiedByLanguageFilter)
    ) {
      return [];
    }
    return Object.values(get(networkDevices)).filter(
      device => get(devicesEmptiedByLanguageFilter)[device.instance_id] === UNDETERMINED,
    );
  });

  const isLoadingChannels = computed(
    () =>
      !get(networkDevicesWithChannels).length &&
      (get(isAwaitingChannels) || get(devicesToCheckWithoutLanguageFilter).length > 0),
  );

  const isLanguageFilterEmpty = computed(
    () =>
      !get(isLoadingChannels) &&
      !get(networkDevicesWithChannels).length &&
      get(isAnyDeviceEmptiedByLanguageFilter),
  );

  return {
    fetchDevices,
    deviceChannelsMap,
    keepDeviceChannelsUpdated,
    isLoadingChannels,
    isLanguageFilterEmpty,
    isLoading,
    setCurrentDevice,
    instanceId,
    baseurl,
    deviceName,
    networkDevices,
    networkDevicesWithChannels,
  };
}
