<template>

  <KModal
    appendToOverlay
    :title="searchPreferencesTitle$()"
    :submitText="continueAction$()"
    :cancelText="cancelAction$()"
    :size="600"
    @submit="$emit('submit', checkedInOrder)"
    @cancel="$emit('cancel')"
  >
    <p
      :id="descriptionId"
      class="description"
    >
      {{ searchPreferencesDescription$() }}
    </p>
    <fieldset
      class="languages"
      :aria-describedby="descriptionId"
    >
      <legend class="visuallyhidden">{{ languageLabel$() }}</legend>
      <div :style="{ columnCount: windowIsSmall ? 1 : 2 }">
        <KCheckbox
          v-for="language in languages"
          :key="language.id"
          v-model="checked"
          :value="language.id"
          class="language"
        >
          <span :lang="language.lang">{{ language.lang_name }}</span>
        </KCheckbox>
      </div>
    </fieldset>
  </KModal>

</template>


<script>

  import { computed, ref } from 'vue';
  import { get } from '@vueuse/core';
  import uniqueId from 'lodash/uniqueId';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import { createTranslator } from 'kolibri/utils/i18n';
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';

  const languagePreferenceModalStrings = createTranslator('LanguagePreferenceModal', {
    searchPreferencesTitle: {
      message: 'Your search preferences',
      context: 'Title of the window where a user selects the languages they prefer to learn in.',
    },
    searchPreferencesDescription: {
      message:
        "Select the languages you'd like to use for learning. Kolibri will focus on showing resources in that language.",
      context: 'Shown above the list of languages that a user can select one or more of.',
    },
  });

  export default {
    name: 'LanguagePreferenceModal',
    setup(props) {
      const { windowIsSmall } = useKResponsiveWindow();
      const { continueAction$, cancelAction$, languageLabel$ } = coreStrings;
      const { searchPreferencesTitle$, searchPreferencesDescription$ } =
        languagePreferenceModalStrings;

      const checked = ref([...props.selected]);
      const checkedInOrder = computed(() =>
        props.languages.map(({ id }) => id).filter(id => get(checked).includes(id)),
      );

      return {
        descriptionId: uniqueId('language-preference-description-'),
        windowIsSmall,
        checked,
        checkedInOrder,
        continueAction$,
        cancelAction$,
        languageLabel$,
        searchPreferencesTitle$,
        searchPreferencesDescription$,
      };
    },
    props: {
      /** Base languages to choose from, as `{ id, lang_name, lang }`, in display order. */
      languages: {
        type: Array,
        required: true,
      },
      /** Ids of the languages checked when the modal opens. */
      selected: {
        type: Array,
        required: true,
      },
    },
  };

</script>


<style lang="scss" scoped>

  .description {
    margin-top: 0;
  }

  .languages {
    min-width: 0;
    padding: 0;
    margin: 0;
    border: 0;
  }

  .language {
    margin-top: 0;
    break-inside: avoid;
  }

  // Same order as kolibri's language-names.scss: 'noto-common' has the glyphs of the interface
  // languages' names, and drawing a name from 'noto-full' fetches its script's whole font.
  .full-fonts-loaded .language {
    font-family: 'noto-common', 'noto-subset', 'noto-full', sans-serif;
  }

</style>
