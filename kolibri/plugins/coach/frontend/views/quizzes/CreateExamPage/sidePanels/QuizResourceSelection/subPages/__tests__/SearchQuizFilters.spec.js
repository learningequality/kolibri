import { ref } from 'vue';
import { fireEvent, render, screen, waitFor } from '@testing-library/vue';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { searchAndFilterStrings } from 'kolibri-common/strings/searchAndFilterStrings';
import { useRouter } from 'vue-router/composables';
import ActivityButtonsGroup from 'kolibri-common/components/SearchFiltersPanel/ActivityButtonsGroup';
import SearchFiltersPanel from 'kolibri-common/components/SearchFiltersPanel';
import { PageNames } from '../../../../../../../constants';
import SearchQuizFilters from '../SearchQuizFilters.vue';

jest.mock('vue-router/composables', () => ({ useRouter: jest.fn() }));

const { activities$ } = createTranslator(ActivityButtonsGroup.name, ActivityButtonsGroup.$trs);
const { keywords$ } = createTranslator(SearchFiltersPanel.name, SearchFiltersPanel.$trs);

function renderComponent({ props = {}, provide = {} } = {}) {
  const router = { push: jest.fn(), back: jest.fn() };
  useRouter.mockReturnValue(router);
  const setTitle = jest.fn();
  const setGoBack = jest.fn();
  const searchFetch = { fetchData: jest.fn() };
  render(SearchQuizFilters, {
    props: { setTitle, setGoBack, searchFetch, ...props },
    provide: {
      availableLearningActivities: ref({ READ: 'wA01urpi' }),
      availableLibraryCategories: ref({
        SCHOOL: {
          value: 'd&WXdXWF',
          nested: { MATHEMATICS: { value: 'd&WXdXWF.qs0Xlaxq', nested: {} } },
        },
      }),
      availableResourcesNeeded: ref({}),
      availableGradeLevels: ref([]),
      availableAccessibilityOptions: ref([]),
      availableLanguages: ref([]),
      searchableLabels: ref(null),
      activeSearchTerms: ref({
        learning_activities: {},
        learner_needs: {},
        accessibility_labels: {},
        grade_levels: {},
        categories: {},
        languages: {},
        keywords: '',
      }),
      searchLoading: ref(false),
      previousRoute: ref(null),
      ...provide,
    },
  });
  const goBack = setGoBack.mock.calls[0][0];
  return { router, goBack, setTitle, setGoBack, searchFetch };
}

describe('SearchQuizFilters', () => {
  it('sets the search title on setup', () => {
    const { setTitle } = renderComponent();
    expect(setTitle).toHaveBeenLastCalledWith(coreStrings.searchLabel$());
  });

  it('sets a go-back that falls back to the resource selection index', () => {
    const { router, goBack } = renderComponent();
    goBack();
    expect(router.push).toHaveBeenCalledWith({ name: PageNames.QUIZ_SELECT_RESOURCES_INDEX });
  });

  it('fetches search data once on setup', () => {
    const { searchFetch } = renderComponent();
    expect(searchFetch.fetchData).toHaveBeenCalledTimes(1);
  });

  it('opening the category search sets its title', async () => {
    const { setTitle } = renderComponent();
    await fireEvent.click(await screen.findByRole('button', { name: coreStrings.school$() }));
    expect(setTitle).toHaveBeenLastCalledWith(searchAndFilterStrings.chooseACategory$());
  });

  it('go-back from the category search closes it and restores the title and go-back', async () => {
    const { goBack, setTitle, setGoBack } = renderComponent();
    await fireEvent.click(await screen.findByRole('button', { name: coreStrings.school$() }));
    const closeCategorySearch = setGoBack.mock.lastCall[0];
    expect(closeCategorySearch).not.toBe(goBack);

    closeCategorySearch();
    await waitFor(() => expect(setTitle).toHaveBeenLastCalledWith(coreStrings.searchLabel$()));
    expect(setGoBack).toHaveBeenLastCalledWith(goBack);
  });

  it('titles the panel with the folder name when a topic is passed', () => {
    renderComponent({ props: { topic: { title: 'Fractions' } } });
    expect(
      screen.getByRole('heading', {
        name: searchAndFilterStrings.searchInFolder$({ folder: 'Fractions' }),
      }),
    ).toBeInTheDocument();
  });

  it('shows the untitled panel heading without a topic', () => {
    renderComponent();
    expect(screen.getByRole('heading', { name: keywords$() })).toBeInTheDocument();
  });

  it('hides the activities section', () => {
    renderComponent();
    expect(screen.queryByRole('heading', { name: activities$() })).not.toBeInTheDocument();
  });

  it('shows the Language section when languages are available', () => {
    renderComponent({ provide: { availableLanguages: ref([{ id: 'es', lang_name: 'Español' }]) } });
    expect(screen.getByRole('heading', { name: coreStrings.languageLabel$() })).toBeInTheDocument();
  });
});
