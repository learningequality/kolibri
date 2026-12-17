import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { ref } from 'vue';
import { render, screen, within } from '@testing-library/vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import { PageNames } from '../../constants.js';
import CopiesModal from '../CopiesModal.vue';
/* eslint-disable import-x/named */
import useContentNodeProgress, {
  useContentNodeProgressMock,
} from '../../composables/useContentNodeProgress';
/* eslint-enable import-x/named */
import SearchResultsGrid from '../SearchResultsGrid.vue';

jest.mock('kolibri-common/composables/useBaseSearch');
jest.mock('../../composables/useContentNodeProgress');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');

const { viewMoreAction$, uncountedAdditionalResults$ } = coreStrings;
const { results$, viewAsList$ } = createTranslator(SearchResultsGrid.name, SearchResultsGrid.$trs);

function renderComponent(props = {}, { windowIsSmall = false } = {}) {
  useKResponsiveWindow.mockImplementation(() => ({
    windowIsSmall,
    windowIsLarge: !windowIsSmall,
    windowBreakpoint: ref(windowIsSmall ? 0 : 4),
  }));
  const router = new VueRouter({
    mode: 'abstract',
    routes: [
      { path: '/topics_topic', name: PageNames.TOPICS_TOPIC },
      { path: '/topics/c/:id', name: PageNames.TOPICS_CONTENT },
    ],
  });
  const rendered = render(SearchResultsGrid, {
    props: {
      results: [{ id: 'r1', title: 'Result 1' }],
      searchLoading: false,
      ...props,
    },
    routes: router,
  });
  return { ...rendered, router };
}

describe('SearchResultsGrid', () => {
  beforeEach(() => {
    useContentNodeProgress.mockImplementation(() => useContentNodeProgressMock());
  });

  it('renders the results count as title when all results are shown', () => {
    renderComponent();
    expect(screen.getByTestId('search-results-title')).toHaveTextContent(results$({ results: 1 }));
  });

  it('renders an uncounted results title when there are more results', () => {
    renderComponent({ more: { next: true } });
    expect(screen.getByTestId('search-results-title')).toHaveTextContent(
      uncountedAdditionalResults$({ num: 1 }),
    );
  });

  it('renders the results grid', () => {
    renderComponent();
    expect(screen.getByTestId('search-results-card-grid')).toBeInTheDocument();
  });

  it('renders the list/grid view toggle buttons', () => {
    renderComponent();
    expect(screen.getByRole('button', { name: viewAsList$() })).toBeInTheDocument();
  });

  it('does not render the view toggle buttons on small screens', () => {
    renderComponent({}, { windowIsSmall: true });
    expect(screen.queryByRole('button', { name: viewAsList$() })).not.toBeInTheDocument();
  });

  it('renders the view more button when more results exist', () => {
    renderComponent({ more: { next: true } });
    expect(screen.getByText(viewMoreAction$())).toBeInTheDocument();
  });

  it('does not render the view more button when there are no more results', () => {
    renderComponent({ more: null });
    expect(screen.queryByText(viewMoreAction$())).not.toBeInTheDocument();
  });

  it('opens Locations and stays on results', async () => {
    const copies = [
      { id: 'first', title: 'First copy', ancestors: [] },
      { id: 'second', title: 'Second copy', ancestors: [] },
    ];
    const { router } = renderComponent(
      {
        results: [{ ...copies[0], copies, is_leaf: true, learning_activities: [] }],
      },
      { windowIsSmall: true },
    );
    const initialRoute = router.currentRoute;
    const { copies$ } = createTranslator(CopiesModal.name, CopiesModal.$trs);

    await userEvent.click(await screen.findByTestId('resource-copies'));

    const dialog = screen.getByRole('dialog', { name: copies$() });
    for (const copy of copies) {
      expect(within(dialog).getByRole('link', { name: copy.title })).toBeVisible();
    }
    expect(router.currentRoute).toBe(initialRoute);
  });

  it('opens the resource from the noninteractive footer area', async () => {
    const result = {
      id: 'resource',
      title: 'Audio resource',
      is_leaf: true,
      learning_activities: [],
      content_id: 'resource-with-progress',
    };
    useContentNodeProgress.mockImplementation(() =>
      useContentNodeProgressMock({ contentNodeProgressMap: { [result.content_id]: 1 } }),
    );
    const { router } = renderComponent({ results: [result] }, { windowIsSmall: true });

    await userEvent.click(screen.getByRole('progressbar'));

    expect(router.currentRoute.name).toBe(PageNames.TOPICS_CONTENT);
    expect(router.currentRoute.params.id).toBe(result.id);
  });
});
