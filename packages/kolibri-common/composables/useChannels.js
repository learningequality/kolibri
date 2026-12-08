/**
 * A composable function containing logic related to channels
 */
import isNil from 'lodash/isNil';
import omitBy from 'lodash/omitBy';
import { ref } from 'vue';
import ChannelResource from 'kolibri-common/apiResources/ChannelResource';
import { currentLanguage } from 'kolibri/utils/i18n';
import { get, set } from '@vueuse/core';
import logger from 'kolibri-logging';

const logging = logger.getLogger(__filename);

// The refs are defined in the outer scope so they can be used as a shared store
const channelsMap = ref({});

const localChannelsCache = ref([]);

function storeChannels(channels) {
  for (const channel of channels) {
    set(get(channelsMap), channel.id, channel);
  }
}

function fetchChannels(params) {
  params = omitBy(params, isNil);
  if (params.base_languages) {
    params.language_variant = currentLanguage;
  }
  return ChannelResource.list({ available: true, ...params }).then(channels => {
    storeChannels(channels);
    if (Object.keys(params).length === 0) {
      set(localChannelsCache, channels);
    }
    return channels;
  });
}

const requestedChannelIds = new Set();
let queuedChannelIds = [];

function fetchQueuedChannels() {
  const ids = queuedChannelIds;
  queuedChannelIds = [];
  return ChannelResource.list({ ids }).then(storeChannels, err => {
    logging.error(`Failed to fetch channels ${ids}`, err);
  });
}

function queueChannelFetch(channelId) {
  if (!channelId || requestedChannelIds.has(channelId)) {
    return;
  }
  requestedChannelIds.add(channelId);
  if (!queuedChannelIds.length) {
    Promise.resolve().then(fetchQueuedChannels);
  }
  queuedChannelIds.push(channelId);
}

function getChannel(channelId) {
  const channel = get(channelsMap)[channelId];
  if (!channel) {
    queueChannelFetch(channelId);
  }
  return channel;
}

function getChannelThumbnail(channelId) {
  const channel = getChannel(channelId);
  if (channel) {
    return channel.thumbnail;
  }
  return '';
}

function getChannelTitle(channelId) {
  const channel = getChannel(channelId);
  if (channel) {
    return channel.name;
  }
  return '';
}

export default function useChannels() {
  return {
    channelsMap,
    localChannelsCache,
    fetchChannels,
    getChannelThumbnail,
    getChannelTitle,
  };
}
