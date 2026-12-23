import { computed, ref } from 'vue';
import { useRoute } from 'vue-router/composables';
import { get } from '@vueuse/core';

/**
 * The ref is defined in the outer scope so it can be used as a shared store.
 * @type {import('vue').Ref<?object>}
 */
export const currentDevice = ref(null);

/**
 * Build a computed ref that runs `callback` against the current device only when
 * the device's `id` or `instance_id` matches the routed device id.
 * @param {import('vue').Ref<?string>} routingDeviceId - Reactive device id from the route.
 * @param {(device: object) => unknown} callback - Selector applied to the matching device.
 * @returns {import('vue').ComputedRef<unknown>} Computed ref returning the selector's
 * result, or undefined when the current device is not the routed device.
 */
function computedDevice(routingDeviceId, callback) {
  return computed(() => {
    const device = get(currentDevice);
    const deviceId = get(routingDeviceId);
    if (device && (device.id === deviceId || device.instance_id === deviceId)) {
      return callback(device);
    }
    return undefined;
  });
}

export function currentDeviceData() {
  const route = useRoute();
  const routingDeviceId = computed(() => route.params.deviceId);

  const instanceId = computedDevice(routingDeviceId, device => device.instance_id);
  const baseurl = computedDevice(routingDeviceId, device => device.base_url);
  const deviceName = computedDevice(routingDeviceId, device => device.device_name);
  const kolibriVersion = computedDevice(routingDeviceId, device => device.kolibri_version);

  return {
    instanceId,
    baseurl,
    deviceName,
    kolibriVersion,
  };
}
