<template>

  <div class="language-preference">
    <div
      v-if="!globalLabelsLoading"
      class="language-preference-row"
    >
      <span class="language-preference-label">{{ yourPreferences$() }}</span>
      <KButton
        appearance="flat-button"
        class="language-chip"
        :class="{ empty: !selectedLanguages.length }"
        :dir="languageDirection"
        :aria-label="chipLabel"
        :appearanceOverrides="chipStyles"
        aria-haspopup="dialog"
        @click="toggleModal(true)"
      >
        <template #icon>
          <KIcon
            :icon="selectedLanguages.length ? 'language' : 'plus'"
            :color="selectedLanguages.length ? $themeTokens.annotation : $themeTokens.primary"
            class="language-chip-icon"
          />
        </template>
        <span class="language-chip-text">
          <bdi
            v-for="(part, index) in chipParts"
            :key="index"
            :lang="part.lang"
            :dir="part.lang ? 'auto' : languageDirection"
          >{{ part.value }}</bdi>
        </span>
        <template #iconAfter>
          <KIcon
            v-if="selectedLanguages.length"
            icon="edit"
            :color="$themeTokens.primary"
            class="language-chip-icon-after"
          />
        </template>
      </KButton>
    </div>
    <p
      v-if="!canFilterCurrentLibrary && selectedLanguages.length"
      data-testid="unfiltered-library-notice"
      class="unfiltered-library-notice"
    >
      {{ unfilteredLibraryNotice$() }}
    </p>
    <LanguagePreferenceModal
      v-if="modalOpen"
      :languages="languages"
      :selected="selectedLanguages.map(language => language.id)"
      @submit="applySelection"
      @cancel="toggleModal(false)"
    />
  </div>

</template>


<script>

  import { computed, onBeforeUnmount, ref, watch } from 'vue';
  import { useRoute } from 'vue-router/composables';
  import { get } from '@vueuse/core';
  import {
    createTranslator,
    formatList,
    formatListToParts,
    languageDirection,
  } from 'kolibri/utils/i18n';
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
  import useBaseLanguages from 'kolibri-common/composables/useBaseLanguages';
  import { injectBaseSearch } from 'kolibri-common/composables/useBaseSearch';
  import useLanguageFilter from '../../composables/useLanguageFilter';
  import LanguagePreferenceModal from './LanguagePreferenceModal';

  export const languagePreferenceChipStrings = createTranslator('LanguagePreferenceChip', {
    yourPreferences: {
      message: 'Your preferences:',
      context:
        'Text shown above the Library search bar, before a button that names the languages the user prefers to learn in.',
    },
    selectedLanguagesLabel: {
      message: 'Change preferred languages. Current selection: {languages}',
      context:
        "Read by screen readers for the button that opens the user's language preferences. 'languages' is a list of language names, e.g. 'English, Español'.",
    },
    allLanguagesLabel: {
      message: 'Change preferred language. Current selection: all languages',
      context:
        "Read by screen readers for the button that opens the user's language preferences, when no language is selected. The button shows the word 'Language', so the translation must contain the translation of that word.",
    },
    unfilteredLibraryNotice: {
      message:
        'This library uses an older version of Kolibri, so it shows resources in all languages.',
      context:
        'Shown when a user with preferred languages browses the library of another device whose version of Kolibri cannot filter resources by language.',
    },
  });

  export default {
    name: 'LanguagePreferenceChip',
    components: {
      LanguagePreferenceModal,
    },
    setup(props, { emit }) {
      const { availableBaseLanguages, globalLabelsLoading } = injectBaseSearch();
      const { baseLanguages, canFilterCurrentLibrary, setLanguagePreference } = useLanguageFilter();
      const { languageLabel$ } = coreStrings;
      const {
        yourPreferences$,
        selectedLanguagesLabel$,
        allLanguagesLabel$,
        unfilteredLibraryNotice$,
      } = languagePreferenceChipStrings;

      const { languages, selectedLanguages } = useBaseLanguages(
        availableBaseLanguages,
        baseLanguages,
      );

      const selectedNames = computed(() =>
        get(selectedLanguages).map(({ lang_name }) => lang_name),
      );

      const chipParts = computed(() => {
        if (!get(selectedNames).length) {
          return [{ value: languageLabel$() }];
        }
        const langs = get(selectedLanguages).map(({ lang }) => lang);
        return formatListToParts(get(selectedNames)).map(({ type, value }) => ({
          value,
          lang: type === 'element' ? langs.shift() : undefined,
        }));
      });

      const chipStyles = computed(() => ({
        ':hover': {
          backgroundColor: get(selectedNames).length
            ? 'var(--palette-grey-v300)'
            : 'var(--brand-primary-v200)',
        },
      }));

      const chipLabel = computed(() =>
        get(selectedNames).length
          ? selectedLanguagesLabel$({ languages: formatList(get(selectedNames)) })
          : allLanguagesLabel$(),
      );

      const modalOpen = ref(false);

      function toggleModal(open) {
        modalOpen.value = open;
        emit('modalToggled', open);
      }

      function applySelection(codes) {
        setLanguagePreference(codes.join(','));
        toggleModal(false);
      }

      const route = useRoute();
      watch(
        () => route.fullPath,
        () => toggleModal(false),
      );
      onBeforeUnmount(() => toggleModal(false));

      return {
        globalLabelsLoading,
        canFilterCurrentLibrary,
        languages,
        selectedLanguages,
        chipParts,
        chipStyles,
        chipLabel,
        modalOpen,
        toggleModal,
        applySelection,
        languageDirection,
        yourPreferences$,
        unfilteredLibraryNotice$,
      };
    },
  };

</script>


<style lang="scss" scoped>

  .language-preference {
    min-height: 36px;
  }

  .language-preference-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    margin-bottom: -8px;
    margin-left: -8px;
  }

  .language-preference-label {
    margin-bottom: 8px;
    margin-left: 8px;
  }

  .language-preference .language-chip {
    display: inline-flex;
    align-items: center;
    max-width: calc(100% - 8px);
    height: 36px;
    min-height: 0;
    padding: 0 12px;
    margin-bottom: 8px;
    margin-left: 8px;
    font-size: 16px;
    font-weight: normal;
    line-height: 24px;
    text-transform: none;
    background-color: var(--palette-grey-v200);
    border-radius: 18px;
  }

  .language-preference .language-chip.empty {
    background-color: var(--brand-primary-v100);
  }

  .language-chip-text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  // KButton wraps the icon slot in a container offset by `top: 4px`
  .language-chip-icon {
    top: -1px;
    flex-shrink: 0;
    margin-right: 8px;
  }

  .language-chip-icon-after {
    top: 0;
    flex-shrink: 0;
    margin-left: 8px;
  }

  .unfiltered-library-notice {
    margin: 8px 0 0;
    font-size: 14px;
    color: var(--tokens-annotation);
    text-align: right;
  }

</style>
