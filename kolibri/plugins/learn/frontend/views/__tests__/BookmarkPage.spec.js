import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import BookmarkPage from '../BookmarkPage';
import makeStore from '../../__tests__/utils/makeStore';

jest.mock('../../composables/useContentNodeProgress');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/useDownloadRequests');
jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri-common/apiResources/ContentNodeResource');

const { bookmarksHeader$, noBookmarks$ } = createTranslator(BookmarkPage.name, BookmarkPage.$trs);
const { removeFromBookmarks$, viewMoreAction$ } = coreStrings;

const firstBookmark = {
  id: 'book-1',
  title: 'Triangles',
  is_leaf: true,
  learning_activities: [],
  grade_levels: [],
  categories: [],
  files: [],
  bookmark: { id: '1' },
};
const secondBookmark = {
  ...firstBookmark,
  id: 'book-2',
  title: 'Fractions',
  bookmark: { id: '2' },
};

function renderBookmarks() {
  return render(BookmarkPage, {
    store: makeStore(),
    routes: new VueRouter({ mode: 'abstract', routes: [] }),
  });
}

describe('Bookmarks', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    urls.__echoUrls();
  });

  it('shows an empty state when the learner has no saved resources', async () => {
    ContentNodeResource.fetchBookmarks.mockResolvedValue({ results: [] });

    renderBookmarks();

    expect(screen.getByRole('heading', { name: bookmarksHeader$() })).toBeInTheDocument();
    expect(await screen.findByTestId('no-bookmarks')).toHaveTextContent(noBookmarks$());
    expect(screen.queryByRole('button', { name: viewMoreAction$() })).not.toBeInTheDocument();
  });

  it('removes the saved resource and shows the empty state when it was the last one', async () => {
    ContentNodeResource.fetchBookmarks.mockResolvedValue({ results: [firstBookmark] });
    renderBookmarks();

    const cardTitle = await screen.findByRole('heading', { name: firstBookmark.title });
    await userEvent.click(screen.getByRole('button', { name: removeFromBookmarks$() }));

    expect(await screen.findByTestId('no-bookmarks')).toHaveTextContent(noBookmarks$());
    expect(cardTitle).not.toBeInTheDocument();
    expect(client).toHaveBeenCalledWith(
      expect.objectContaining({ method: 'DELETE', url: '/kolibri:core:bookmarks_detail/1' }),
    );
  });

  it('adds the next page to the existing bookmarks and hides View more once it is exhausted', async () => {
    const nextPage = { available: true, limit: 25, cursor: 'next' };
    ContentNodeResource.fetchBookmarks
      .mockResolvedValueOnce({ results: [firstBookmark], more: nextPage })
      .mockResolvedValueOnce({ results: [secondBookmark] });

    renderBookmarks();
    expect(await screen.findByRole('heading', { name: firstBookmark.title })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: viewMoreAction$() }));

    expect(await screen.findByRole('heading', { name: secondBookmark.title })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: firstBookmark.title })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: viewMoreAction$() })).not.toBeInTheDocument();
    expect(ContentNodeResource.fetchBookmarks).toHaveBeenLastCalledWith({ params: nextPage });
  });
});
