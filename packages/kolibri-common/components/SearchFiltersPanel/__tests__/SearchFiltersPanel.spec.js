import Vue, { ref } from 'vue';
import { render, screen } from '@testing-library/vue';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import SearchFiltersPanel from '../index.vue';

const { keywords$ } = createTranslator(SearchFiltersPanel.name, SearchFiltersPanel.$trs);

const defaultSearchTerms = {
  learning_activities: {},
  learner_needs: {},
  accessibility_labels: {},
  grade_levels: {},
  categories: {},
  keywords: '',
};

function renderComponent(props = {}, provide = {}) {
  return render(SearchFiltersPanel, {
    props: {
      ...props,
    },
    provide: {
      availableLearningActivities: ref({}),
      availableLibraryCategories: ref({}),
      availableResourcesNeeded: ref({}),
      availableGradeLevels: ref([]),
      availableAccessibilityOptions: ref([]),
      availableLanguages: ref([]),
      searchableLabels: ref(null),
      // SearchFiltersPanel drives its model from the injected search terms.
      activeSearchTerms: ref({ ...defaultSearchTerms }),
      searchLoading: ref(false),
      ...provide,
    },
  });
}

describe('SearchFiltersPanel', () => {
  describe('hideKeywords prop', () => {
    it('shows the keywords section by default', () => {
      renderComponent();
      expect(screen.getByRole('heading', { name: keywords$() })).toBeInTheDocument();
      expect(screen.getByRole('searchbox')).toBeInTheDocument();
    });

    it('hides the keywords section when hideKeywords is true', () => {
      renderComponent({ hideKeywords: true });
      expect(screen.queryByRole('heading', { name: keywords$() })).not.toBeInTheDocument();
      expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    });
  });

  it('accepts search terms without a languages key', () => {
    const consoleError = jest.spyOn(console, 'error').mockImplementation(() => {});
    Vue.config.silent = false;
    try {
      renderComponent();
    } finally {
      Vue.config.silent = true;
    }
    expect(consoleError).not.toHaveBeenCalledWith(
      expect.stringContaining('custom validator check failed'),
    );
    consoleError.mockRestore();
  });

  it('renders no language section when no languages are available', () => {
    renderComponent();
    expect(
      screen.queryByRole('heading', { name: coreStrings.languageLabel$() }),
    ).not.toBeInTheDocument();
  });

  it('renders a language section when languages are available', () => {
    renderComponent(
      {},
      {
        availableLanguages: ref([{ id: 'es', lang_name: 'Español' }]),
        activeSearchTerms: ref({ ...defaultSearchTerms, languages: {} }),
      },
    );
    expect(screen.getByRole('heading', { name: coreStrings.languageLabel$() })).toBeInTheDocument();
  });
});
