import ChannelResource from 'kolibri-common/apiResources/ChannelResource';

jest.mock('kolibri-common/apiResources/ChannelResource');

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
    it('sends a false param to the server', async () => {
      const { fetchChannels } = createUseChannels();
      await fetchChannels({ include_coach_content: false });

      expect(ChannelResource.list).toHaveBeenCalledWith(
        expect.objectContaining({ include_coach_content: false }),
      );
    });

    it('drops an undefined param and caches local channels', async () => {
      const { fetchChannels, localChannelsCache } = createUseChannels();
      await fetchChannels({ baseurl: undefined });

      expect(ChannelResource.list.mock.calls[0][0]).not.toHaveProperty('baseurl');
      expect(localChannelsCache.value).toEqual(channels);
    });
  });
});
