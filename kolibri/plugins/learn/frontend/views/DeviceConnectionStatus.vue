<template>

  <span v-if="isDisconnected">
    <span
      class="inner"
      style="font-size: 14px;"
    >
      {{ coreString('disconnected') }}
    </span>
    <KIconButton
      icon="disconnected"
      data-testid="disconnected-icon"
      :color="color"
      :tooltip="coreString('disconnected')"
      :ariaLabel="coreString('disconnected')"
    />
  </span>

</template>


<script>

  import { useTimeoutPoll } from '@vueuse/core';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import { NetworkLocationResource } from 'kolibri-common/apiResources/NetworkLocationResource';
  import RemoteChannelResource from 'kolibri-common/apiResources/RemoteChannelResource';
  import { ref } from 'vue';
  import { KolibriStudioId } from '../constants';
  import commonLearnStrings from './commonLearnStrings';

  export default {
    name: 'DeviceConnectionStatus',
    mixins: [commonCoreStrings, commonLearnStrings],
    setup(props) {
      const isDisconnected = ref(false);

      function fetchDevice() {
        // Because the network location endpoint doesn't currently report status
        // about special static locations like Kolibri Studio and KDP, Studio is
        // checked through its own status endpoint instead.
        // Once that functionality has been enabled, this can be cleaned up!
        if (props.deviceId === KolibriStudioId) {
          return RemoteChannelResource.getKolibriStudioStatus();
        }
        return NetworkLocationResource.retrieve(props.deviceId);
      }

      async function pollDevice() {
        try {
          const device = await fetchDevice();
          isDisconnected.value = !device.available;
        } catch {
          isDisconnected.value = true;
        }
      }

      useTimeoutPoll(pollDevice, 5000, { immediate: true });

      return {
        isDisconnected,
      };
    },
    props: {
      deviceId: {
        type: String,
        required: true,
      },
      color: {
        type: String,
        // 'primary' by default, but could add more later
        default: 'primary',
      },
    },
  };

</script>
