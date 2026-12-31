<template>

  <span v-if="languages.length">
    <bdi
      v-for="(part, index) in parts"
      :key="index"
      :lang="part.lang"
      :dir="part.lang ? 'auto' : languageDirection"
      class="language-name"
    >{{ part.value }}</bdi>
  </span>
  <KEmptyPlaceholder
    v-else
    data-testid="language-empty"
  />

</template>


<script>

  import { computed } from 'vue';
  import { formatListToParts, languageDirection } from 'kolibri/utils/i18n';

  export default {
    name: 'LanguageDisplayText',
    setup(props) {
      const parts = computed(() => {
        const langs = props.languages.map(({ lang }) => lang);
        return formatListToParts(props.languages.map(({ lang_name }) => lang_name)).map(
          ({ type, value }) => ({
            value,
            lang: type === 'element' ? langs.shift() : undefined,
          }),
        );
      });

      return {
        parts,
        languageDirection,
      };
    },
    props: {
      /** Base languages, as `{ lang_name, lang }` from `useBaseLanguages`, in display order. */
      languages: {
        type: Array,
        required: true,
      },
    },
  };

</script>


<style lang="scss" scoped>

  // 'noto-common' has a taller default line height than the text around the names.
  .language-name {
    line-height: 0;
  }

  // Same order as kolibri's language-names.scss: 'noto-common' has the glyphs of the interface
  // languages' names, and drawing a name from 'noto-full' fetches its script's whole font.
  .full-fonts-loaded .language-name {
    font-family: 'noto-common', 'noto-subset', 'noto-full', sans-serif;
  }

</style>
