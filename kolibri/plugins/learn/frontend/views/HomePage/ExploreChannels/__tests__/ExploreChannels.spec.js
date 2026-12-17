import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { render, screen } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';

import { PageNames } from '../../../../constants';
import ExploreChannels from '../index';

const { viewAll$ } = coreStrings;
const { header$ } = createTranslator(ExploreChannels.name, ExploreChannels.$trs);

const TEST_CHANNELS = [
  {
    id: 'channel-1',
    name: 'Channel 1',
    root: 'root-1',
  },
  {
    id: 'channel-2',
    name: 'Channel 2',
    root: 'root-2',
  },
  {
    id: 'channel-3',
    name: 'Channel 3',
    root: 'root-3',
  },
  {
    id: 'channel-4',
    name: 'Channel 4',
    root: 'root-4',
  },
];

function renderComponent(props) {
  const router = new VueRouter({
    mode: 'abstract',
    routes: [
      { name: PageNames.LIBRARY, path: '/library' },
      { name: PageNames.TOPICS_TOPIC, path: '/topics/t/:id' },
    ],
  });
  render(ExploreChannels, { props, routes: router });
  return { router };
}

function queryChannelLink(channel) {
  return screen.queryByRole('link', { name: channel.name });
}

function queryViewAllLink() {
  return screen.queryByRole('link', { name: viewAll$() });
}

describe(`ExploreChannels`, () => {
  it(`smoke test`, () => {
    renderComponent({ channels: [] });
    expect(screen.getByRole('heading', { name: header$() })).toBeInTheDocument();
  });

  describe(`when 'short' is falsy`, () => {
    it(`shows a link to every channel`, () => {
      renderComponent({ channels: TEST_CHANNELS });
      TEST_CHANNELS.forEach(channel => {
        expect(queryChannelLink(channel)).toBeInTheDocument();
      });
    });

    it(`does not show the 'View all' link`, () => {
      renderComponent({ channels: TEST_CHANNELS });
      expect(queryViewAllLink()).not.toBeInTheDocument();
    });
  });

  describe(`when 'short' is truthy`, () => {
    it(`shows links to the first three channels only`, () => {
      renderComponent({ channels: TEST_CHANNELS, short: true });
      TEST_CHANNELS.slice(0, 3).forEach(channel => {
        expect(queryChannelLink(channel)).toBeInTheDocument();
      });
      expect(queryChannelLink(TEST_CHANNELS[3])).not.toBeInTheDocument();
    });

    it(`does not show the 'View all' link when there are no more than three channels`, () => {
      renderComponent({ channels: TEST_CHANNELS.slice(0, 3), short: true });
      expect(queryViewAllLink()).not.toBeInTheDocument();
    });

    it(`shows the 'View all' link when there are more than three channels`, () => {
      renderComponent({ channels: TEST_CHANNELS, short: true });
      expect(queryViewAllLink()).toBeInTheDocument();
    });

    it(`clicking the 'View all' link navigates to the library page`, async () => {
      const { router } = renderComponent({ channels: TEST_CHANNELS, short: true });
      await userEvent.click(queryViewAllLink());
      expect(router.currentRoute.name).toBe(PageNames.LIBRARY);
    });
  });

  it(`clicking a channel navigates to the channel page`, async () => {
    const { router } = renderComponent({ channels: TEST_CHANNELS });
    await userEvent.click(queryChannelLink(TEST_CHANNELS[0]));
    expect(router.currentRoute.name).toBe(PageNames.TOPICS_TOPIC);
    expect(router.currentRoute.params).toEqual({ id: TEST_CHANNELS[0].root });
  });
});
