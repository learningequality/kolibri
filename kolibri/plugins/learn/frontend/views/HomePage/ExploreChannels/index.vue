<template>

  <section>
    <KFixedGrid :numCols="3">
      <KFixedGridItem :span="2">
        <h2 :style="{ marginTop: 0 }">
          <KLabeledIcon
            icon="channel"
            :label="$tr('header')"
          />
        </h2>
      </KFixedGridItem>
      <KFixedGridItem
        :span="1"
        alignment="right"
      >
        <KRouterLink
          v-if="displayAllChannelsLink"
          :text="coreString('viewAll')"
          :to="allChannelsLink"
          data-testid="viewAllLink"
        />
      </KFixedGridItem>
    </KFixedGrid>

    <LanguageFilterEmptyMessage
      v-if="!channels.length"
      context="channels"
      :showAllLanguages="showAllLanguages"
    />
    <CardGrid
      v-else
      :gridType="1"
    >
      <BaseChannelCard
        v-for="(channel, idx) in visibleChannels"
        :key="idx"
        data-testid="channelLink"
        :channel="channel"
        :to="getChannelLink(channel)"
      />
    </CardGrid>
  </section>

</template>


<script>

  import { computed } from 'vue';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
  import useContentLink from '../../../composables/useContentLink';
  import { PageNames } from '../../../constants';
  import CardGrid from '../../cards/CardGrid';
  import BaseChannelCard from '../../cards/BaseChannelCard';
  import LanguageFilterEmptyMessage from '../../LanguageFilterEmptyMessage';

  export default {
    name: 'ExploreChannels',
    components: {
      CardGrid,
      BaseChannelCard,
      LanguageFilterEmptyMessage,
    },
    mixins: [commonCoreStrings],
    setup() {
      const { languagePreference } = useLanguagePreference();
      const { genContentLinkBackLinkCurrentPage } = useContentLink();
      const allChannelsLink = computed(() => ({
        name: PageNames.LIBRARY,
        query: { base_languages: languagePreference.value },
      }));
      function getChannelLink(channel) {
        const link = genContentLinkBackLinkCurrentPage(channel.root);
        return { ...link, query: { ...link.query, base_languages: languagePreference.value } };
      }
      return { allChannelsLink, getChannelLink };
    },
    props: {
      channels: {
        type: Array,
        required: true,
      },
      /**
       * If there are more than four channels, only first four of them
       * and "View all" link will be displayed if `true`
       */
      short: {
        type: Boolean,
        required: false,
        default: false,
      },
      showAllLanguages: {
        type: Function,
        required: true,
      },
    },
    computed: {
      visibleChannels() {
        if (!this.channels) {
          return [];
        }
        if (this.short) {
          return this.channels.slice(0, 3);
        }
        return this.channels;
      },
      displayAllChannelsLink() {
        return this.channels && this.channels.length > this.visibleChannels.length;
      },
    },
    $trs: {
      header: {
        message: 'Explore channels',
        context: "Heading in the 'Learn' section where users can view channels.",
      },
    },
  };

</script>
