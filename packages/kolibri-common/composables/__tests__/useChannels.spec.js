/* global flushPromises */
import * as vue from 'vue';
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
      // A freshly loaded Vue schedules its devtools tip on a timer, which
      // flushPromises would let fire inside the test.
      jest.doMock('vue', () => vue);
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

    it('sends no language variant without base_languages and caches local channels', async () => {
      const { fetchChannels, localChannelsCache } = createUseChannels();
      await fetchChannels();

      expect(ChannelResource.list).toHaveBeenCalledWith({ available: true });
      expect(localChannelsCache.value).toEqual(channels);
    });

    it('sends the interface language variant with base_languages to a peer', async () => {
      const { fetchChannels } = createUseChannels();
      await fetchChannels({ baseurl: 'http://peer', base_languages: 'es' });

      expect(ChannelResource.list).toHaveBeenCalledWith({
        available: true,
        baseurl: 'http://peer',
        base_languages: 'es',
        language_variant: 'es-419',
      });
    });
  });

  describe('reading a channel missing from channelsMap', () => {
    const channelA = { id: 'a', name: 'Channel A', thumbnail: 'a.png' };
    const channelB = { id: 'b', name: 'Channel B', thumbnail: 'b.png' };

    it('fetches every channel read in the same tick with one request', async () => {
      ChannelResource.list.mockResolvedValue([channelA, channelB]);
      const { getChannelTitle, getChannelThumbnail } = createUseChannels();

      getChannelTitle('a');
      getChannelThumbnail('b');
      getChannelTitle('a');
      await flushPromises();

      expect(ChannelResource.list).toHaveBeenCalledTimes(1);
      expect(ChannelResource.list).toHaveBeenCalledWith({ ids: ['a', 'b'] });
      expect(getChannelTitle('a')).toBe('Channel A');
      expect(getChannelThumbnail('b')).toBe('b.png');
    });

    it('does not fetch a channel that fetchChannels stored', async () => {
      ChannelResource.list.mockResolvedValue([channelA]);
      const { fetchChannels, getChannelTitle } = createUseChannels();
      await fetchChannels();
      ChannelResource.list.mockClear();

      getChannelTitle('a');
      await flushPromises();

      expect(ChannelResource.list).not.toHaveBeenCalled();
    });

    it('does not fetch a channel again while its request is pending', async () => {
      ChannelResource.list.mockReturnValue(new Promise(() => {}));
      const { getChannelTitle } = createUseChannels();

      getChannelTitle('a');
      await flushPromises();
      getChannelTitle('a');
      await flushPromises();

      expect(ChannelResource.list).toHaveBeenCalledTimes(1);
    });

    it('does not fetch a channel again after its request fails', async () => {
      ChannelResource.list.mockRejectedValue(new Error('offline'));
      const { getChannelTitle } = createUseChannels();

      getChannelTitle('a');
      await flushPromises();
      expect(getChannelTitle('a')).toBe('');
      await flushPromises();

      expect(ChannelResource.list).toHaveBeenCalledTimes(1);
    });

    it('does not fetch a channel again that the server did not return', async () => {
      ChannelResource.list.mockResolvedValue([]);
      const { getChannelTitle } = createUseChannels();

      getChannelTitle('a');
      await flushPromises();
      getChannelTitle('a');
      await flushPromises();

      expect(ChannelResource.list).toHaveBeenCalledTimes(1);
    });

    it('updates a channel title already being read once the channel arrives', async () => {
      ChannelResource.list.mockResolvedValue([channelB]);
      const { getChannelTitle } = createUseChannels();
      const title = vue.computed(() => getChannelTitle('b'));
      expect(title.value).toBe('');

      await flushPromises();

      expect(title.value).toBe('Channel B');
    });
  });
});
