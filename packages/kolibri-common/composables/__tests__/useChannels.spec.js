import ChannelResource from 'kolibri-common/apiResources/ChannelResource';

jest.mock('kolibri-common/apiResources/ChannelResource');
jest.mock('kolibri/utils/i18n', () => ({
  ...jest.requireActual('kolibri/utils/i18n'),
  currentLanguage: 'es-419',
}));

describe('useChannels', () => {
  const channels = [{ id: 'channel-1', name: 'Channel 1' }];

  function createUseChannels() {
    let useChannels;
    jest.isolateModules(() => {
      useChannels = require('../useChannels').default;
    });
    return useChannels();
  }

  beforeEach(() => {
    jest.clearAllMocks();
    ChannelResource.list.mockResolvedValue(channels);
  });

  describe('fetchChannels', () => {
    it('sends the interface language variant and caches local channels', async () => {
      const { fetchChannels, localChannelsCache } = createUseChannels();
      await fetchChannels();

      expect(ChannelResource.list).toHaveBeenCalledWith({
        available: true,
        language_variant: 'es-419',
      });
      expect(localChannelsCache.value).toEqual(channels);
    });

    it('sends the interface language variant to a peer without caching its channels', async () => {
      const { fetchChannels, localChannelsCache } = createUseChannels();
      await fetchChannels({ baseurl: 'http://peer' });

      expect(ChannelResource.list).toHaveBeenCalledWith({
        available: true,
        baseurl: 'http://peer',
        language_variant: 'es-419',
      });
      expect(localChannelsCache.value).toEqual([]);
    });
  });
});
