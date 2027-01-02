import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import { ref } from 'vue';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { createTranslator } from 'kolibri/utils/i18n';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
/* eslint-disable import-x/named */
import useLearnerResources, {
  useLearnerResourcesMock,
} from '../../composables/useLearnerResources';
/* eslint-enable import-x/named */
import ResumableContentGrid from '../LibraryPage/ResumableContentGrid';

jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');
jest.mock('../../composables/useContentLink');
jest.mock('../../composables/useDownloadRequests');
jest.mock('../../composables/useLearnerResources');

const { recent$, viewAsList$, viewAsGrid$ } = createTranslator(
  ResumableContentGrid.name,
  ResumableContentGrid.$trs,
);
const { showMoreAction$, viewMoreAction$ } = coreStrings;
const resources = Array.from({ length: 6 }, (_, index) => ({
  id: `resource-${index + 1}`,
  title: `Resource ${index + 1}`,
  is_leaf: true,
  learning_activities: [],
  files: [],
}));

function renderGrid({ nodes = resources, more = null, smallScreen = false } = {}) {
  const fetchMore = jest.fn();
  useLearnerResources.mockImplementation(() =>
    useLearnerResourcesMock({
      resumableContentNodes: nodes,
      moreResumableContentNodes: more,
      fetchMoreResumableContentNodes: fetchMore,
    }),
  );
  useKResponsiveWindow.mockReturnValue({
    windowIsSmall: smallScreen,
    windowIsLarge: !smallScreen,
    windowBreakpoint: ref(smallScreen ? 0 : 4),
  });

  return {
    ...render(ResumableContentGrid, {
      routes: new VueRouter({ mode: 'abstract', routes: [] }),
    }),
    fetchMore,
  };
}

describe('Resumable content', () => {
  it('has no Recent section when the learner has no resources to resume', () => {
    renderGrid({ nodes: [] });

    expect(screen.queryByRole('heading', { name: recent$() })).not.toBeInTheDocument();
  });

  it('lets the learner switch to list view on a larger screen', async () => {
    const { emitted } = renderGrid();
    expect(screen.getByRole('heading', { name: recent$() })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: viewAsGrid$() })).toBeDisabled();

    await userEvent.click(screen.getByRole('button', { name: viewAsList$() }));

    expect(emitted().setCardStyle).toEqual([['list']]);
  });

  it('keeps resources visible without the layout controls on a small screen', () => {
    renderGrid({ smallScreen: true });

    expect(screen.getByRole('heading', { name: resources[0].title })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: viewAsList$() })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: viewAsGrid$() })).not.toBeInTheDocument();
  });

  it('reveals the rest of the loaded resources before offering to fetch another page', async () => {
    const { fetchMore } = renderGrid({ more: { cursor: 'next', resume: true } });

    expect(screen.getByRole('heading', { name: resources[0].title })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: resources[5].title })).not.toBeInTheDocument();
    expect(screen.queryByTestId('view-more-resumable-nodes-button')).not.toBeInTheDocument();

    const showMoreButton = screen.getByTestId('show-more-resumable-nodes-button');
    expect(showMoreButton).toHaveTextContent(showMoreAction$());
    await userEvent.click(showMoreButton);

    expect(screen.getByRole('heading', { name: resources[5].title })).toBeInTheDocument();
    expect(screen.queryByTestId('show-more-resumable-nodes-button')).not.toBeInTheDocument();
    expect(fetchMore).not.toHaveBeenCalled();

    const viewMoreButton = screen.getByTestId('view-more-resumable-nodes-button');
    expect(viewMoreButton).toHaveTextContent(viewMoreAction$());
    await userEvent.click(viewMoreButton);

    expect(fetchMore).toHaveBeenCalledTimes(1);
  });

  it('has no more controls when all resources fit in the initial list', () => {
    renderGrid({ nodes: resources.slice(0, 1) });

    expect(screen.getByRole('heading', { name: resources[0].title })).toBeInTheDocument();
    expect(screen.queryByTestId('show-more-resumable-nodes-button')).not.toBeInTheDocument();
    expect(screen.queryByTestId('view-more-resumable-nodes-button')).not.toBeInTheDocument();
  });
});
