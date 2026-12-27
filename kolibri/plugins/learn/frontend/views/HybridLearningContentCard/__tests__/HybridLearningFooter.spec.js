import { render, screen, waitFor, within } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
/* eslint-disable import-x/named */
import useDownloadRequests, {
  useDownloadRequestsMock,
} from '../../../composables/useDownloadRequests';
/* eslint-enable import-x/named */
import { PageNames } from '../../../constants';
import ResourceCard from '../../cards/ResourceCard.vue';
import HybridLearningFooter from '../HybridLearningFooter.vue';

jest.mock('../../../composables/useDownloadRequests');

const { removeFromMyLibraryAction$ } = createTranslator(
  HybridLearningFooter.name,
  HybridLearningFooter.$trs,
);

const contentNode = {
  id: 'audio',
  title: 'Audio resource',
  is_leaf: true,
  learning_activities: [],
  files: [],
};

function renderFooter(footerProps, listeners) {
  const router = new VueRouter({
    mode: 'abstract',
    routes: [{ path: '/resource', name: PageNames.TOPICS_CONTENT }],
  });
  render(
    {
      render(h) {
        return h(ResourceCard, {
          props: { contentNode, to: { name: PageNames.TOPICS_CONTENT } },
          scopedSlots: {
            footer: () =>
              h(HybridLearningFooter, {
                props: { contentNode, ...footerProps },
                on: listeners,
              }),
          },
        });
      },
    },
    { routes: router },
  );
  return { router, initialRoute: router.currentRoute };
}

describe('HybridLearningFooter', () => {
  let addDownloadRequest;

  function mockDownloadRequests(downloadRequestMap = {}) {
    addDownloadRequest = jest.fn(() => Promise.resolve());
    useDownloadRequests.mockImplementation(() =>
      useDownloadRequestsMock({ downloadRequestMap, addDownloadRequest }),
    );
  }

  beforeEach(() => mockDownloadRequests());

  it('requests bookmark removal and stays on the page', async () => {
    const removeFromBookmarks = jest.fn();
    const { router, initialRoute } = renderFooter({ bookmarked: true }, { removeFromBookmarks });

    await userEvent.click(screen.getByRole('button', { name: coreStrings.removeFromBookmarks$() }));

    expect(removeFromBookmarks).toHaveBeenCalledTimes(1);
    expect(router.currentRoute).toBe(initialRoute);
  });

  it('requests the information panel and stays on the page', async () => {
    const toggleInfoPanel = jest.fn();
    const { router, initialRoute } = renderFooter({}, { toggleInfoPanel });

    await userEvent.click(screen.getByRole('button', { name: coreStrings.viewInformation$() }));

    expect(toggleInfoPanel).toHaveBeenCalledTimes(1);
    expect(router.currentRoute).toBe(initialRoute);
  });

  it('requests a download and stays on the page', async () => {
    const { router, initialRoute } = renderFooter({ allowDownloads: true });

    await userEvent.click(screen.getByRole('button', { name: coreStrings.downloadAction$() }));

    expect(addDownloadRequest).toHaveBeenCalledWith(contentNode);
    expect(router.currentRoute).toBe(initialRoute);
  });

  describe('a downloaded resource', () => {
    async function openMenu() {
      mockDownloadRequests({ [contentNode.id]: {} });
      const rendered = renderFooter({ allowDownloads: true });
      const user = userEvent.setup();
      await user.click(screen.getByRole('button', { name: coreStrings.moreOptions$() }));
      const option = screen.getByRole('menuitem', { name: removeFromMyLibraryAction$() });
      return { ...rendered, user, option };
    }

    it('opens the removal confirmation by Enter and stays on the page', async () => {
      const { user, router, initialRoute, option } = await openMenu();

      option.focus();
      await user.keyboard('{Enter>}');
      const dialog = await screen.findByRole('dialog', { name: removeFromMyLibraryAction$() });
      await waitFor(() => expect(dialog).toContainElement(document.activeElement));
      await user.keyboard('{/Enter}');

      expect(dialog).toBeVisible();
      expect(router.currentRoute).toBe(initialRoute);
    });

    it('focuses More options when Esc closes the menu', async () => {
      const { user, option } = await openMenu();

      option.focus();
      await user.keyboard('{Escape}');

      await waitFor(() =>
        expect(screen.getByRole('button', { name: coreStrings.moreOptions$() })).toHaveFocus(),
      );
      expect(
        screen.queryByRole('menuitem', { name: removeFromMyLibraryAction$() }),
      ).not.toBeInTheDocument();
    });

    it('cancels removal and stays on the page', async () => {
      const { user, router, initialRoute, option } = await openMenu();
      await user.click(option);
      const dialog = screen.getByRole('dialog', { name: removeFromMyLibraryAction$() });

      await user.click(within(dialog).getByRole('button', { name: coreStrings.cancelAction$() }));

      expect(dialog).not.toBeInTheDocument();
      expect(router.currentRoute).toBe(initialRoute);
    });
  });
});
