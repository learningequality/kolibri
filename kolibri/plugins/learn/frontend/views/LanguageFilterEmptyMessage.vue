<template>

  <div class="language-filter-empty">
    <KIcon
      icon="language"
      class="language-filter-empty-icon"
    />
    <strong
      data-testid="language-filter-empty-title"
      class="language-filter-empty-title"
    >
      {{ title }}
    </strong>
    <p
      data-testid="language-filter-empty-description"
      class="language-filter-empty-description"
    >
      {{ languageFilterAppliedDescription$() }}
    </p>
    <KButton
      primary
      appearance="raised-button"
      :text="showAllLanguagesAction$()"
      @click="showAllLanguages()"
    />
  </div>

</template>


<script>

  import { computed } from 'vue';
  import { createTranslator } from 'kolibri/utils/i18n';

  export const languageFilterEmptyMessageStrings = createTranslator('LanguageFilterEmptyMessage', {
    noChannelsTitle: {
      message: 'No channels',
      context:
        'Title shown in place of the channel list when the user’s language preference filters out every channel.',
    },
    noResourcesTitle: {
      message: 'No resources',
      context:
        'Title shown in place of the resources in a folder when the user’s language preference filters out every resource.',
    },
    languageFilterAppliedDescription: {
      message: 'Your language preference is being applied. You can show all languages instead.',
      context:
        'Shown below the "No channels" or "No resources" title when the user’s language preference filters out every item.',
    },
    showAllLanguagesAction: {
      message: 'Show all languages',
      context:
        'Button that removes the language filter so that resources in every language are listed.',
    },
  });

  export default {
    name: 'LanguageFilterEmptyMessage',
    setup(props) {
      const {
        noChannelsTitle$,
        noResourcesTitle$,
        languageFilterAppliedDescription$,
        showAllLanguagesAction$,
      } = languageFilterEmptyMessageStrings;
      const title = computed(() =>
        props.context === 'resources' ? noResourcesTitle$() : noChannelsTitle$(),
      );
      return { title, languageFilterAppliedDescription$, showAllLanguagesAction$ };
    },
    props: {
      context: {
        type: String,
        required: true,
        validator: value => ['channels', 'resources'].includes(value),
      },
      showAllLanguages: {
        type: Function,
        required: true,
      },
    },
  };

</script>


<style lang="scss" scoped>

  .language-filter-empty {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 24px;
    text-align: center;
  }

  .language-filter-empty-icon {
    width: 48px;
    height: 48px;
  }

  .language-filter-empty-title {
    margin-top: 16px;
    font-size: 16px;
  }

  .language-filter-empty-description {
    margin: 8px 0 16px;
    font-size: 14px;
    color: var(--tokens-annotation);
  }

</style>
