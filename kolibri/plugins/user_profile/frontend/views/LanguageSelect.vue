<template>

  <div
    role="group"
    :aria-label="languageLabel$()"
    :aria-describedby="helperTextId"
  >
    <KSelect
      class="language-select"
      multiple
      :label="languageLabel$()"
      :options="options"
      :value="selected"
      :disabled="disabled"
      @input="updateValue"
    >
      <template
        v-if="selectedLanguages.length"
        #display
      >
        <LanguageDisplayText :languages="selectedLanguages" />
      </template>
      <template #option="{ option, selected: isSelected }">
        <KIcon
          :icon="isSelected ? 'checked' : 'unchecked'"
          :color="isSelected ? $themeTokens.primary : $themeTokens.annotation"
          class="option-icon"
        />
        <LanguageDisplayText :languages="[{ lang_name: option.label, lang: option.lang }]" />
      </template>
    </KSelect>
    <p
      :id="helperTextId"
      class="helper-text"
    >
      {{ languageHelperText$() }}
    </p>
  </div>

</template>


<script>

  import { computed, ref } from 'vue';
  import uniqueId from 'lodash/uniqueId';
  import { createTranslator } from 'kolibri/utils/i18n';
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
  import useBaseLanguages from 'kolibri-common/composables/useBaseLanguages';
  import LanguageDisplayText from 'kolibri-common/components/LanguageDisplayText';
  import useLibraryLanguages from '../composables/useLibraryLanguages';

  export const languageSelectStrings = createTranslator('LanguageSelect', {
    languageHelperText: {
      message: 'Kolibri will focus on showing resources in the language you select',
      context:
        "Shown under the 'Language' field when a user edits their profile. The field selects the languages the user prefers to learn in.",
    },
  });

  function toOption({ id, lang_name, lang }) {
    return { value: id, label: lang_name, lang };
  }

  export default {
    name: 'LanguageSelect',
    components: {
      LanguageDisplayText,
    },
    setup(props, { emit }) {
      const initialValue = ref(props.value);
      const { languages } = useBaseLanguages(useLibraryLanguages(), initialValue);
      const selectedLanguages = computed(() => {
        const codes = props.value.split(',');
        return languages.value.filter(({ id }) => codes.includes(id));
      });
      const { languageLabel$ } = coreStrings;
      const { languageHelperText$ } = languageSelectStrings;

      const options = computed(() => languages.value.map(toOption));
      const selected = computed(() => selectedLanguages.value.map(toOption));

      function updateValue(selectedOptions) {
        const codes = selectedOptions.map(({ value }) => value);
        emit(
          'update:value',
          languages.value
            .map(({ id }) => id)
            .filter(id => codes.includes(id))
            .join(','),
        );
      }

      return {
        options,
        selected,
        selectedLanguages,
        updateValue,
        helperTextId: uniqueId('language-helper-text-'),
        languageLabel$,
        languageHelperText$,
      };
    },
    props: {
      /** Comma-joined base language codes, or `''` for all languages. */
      value: {
        type: String,
        required: true,
      },
      disabled: {
        type: Boolean,
        default: false,
      },
    },
  };

</script>


<style lang="scss" scoped>

  .language-select {
    margin-bottom: 0;
  }

  // KSelect clips this box at 22px, which cuts the subscripts of Kannada names.
  .language-select /deep/ .ui-select-display-value {
    height: 26px;
    margin-bottom: -4px;
  }

  // KSelect moves an empty multi-select's label down to the value line and drops its top padding.
  .language-select.ui-select.has-floating-label /deep/ .ui-select-label-text.is-inline {
    padding-top: 9px;
    transform: none;
  }

  .option-icon {
    top: 0;
    flex-shrink: 0;
    width: 24px;
    height: 24px;
    margin-right: 8px;
  }

  .helper-text {
    margin: 8px 0 0;
    font-size: 14px;
    line-height: 1.2;
    color: var(--tokens-annotation);
  }

</style>
