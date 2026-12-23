<template>

  <div>
    <KGrid
      gutter="0"
      class="grid"
    >
      <KGridItem
        :layout12="{ span: 6 }"
        :layout8="{ span: 4 }"
        :layout4="{ span: 4 }"
      >
        <h2 class="other-libraries-heading section-heading">
          {{ injectedtr('otherLibraries') }}
        </h2>
      </KGridItem>

      <KGridItem
        :layout12="{ span: 12 }"
        :layout8="{ span: 8 }"
        :layout4="{ span: 4 }"
        class="connection-status"
      >
        <div class="sync-status">
          <span
            v-show="searchingOtherLibraries"
            data-testid="searching"
          >
            <span data-testid="searching-label">{{ injectedtr('searchingOtherLibrary') }}</span>
            &nbsp;&nbsp;
            <span>
              <KCircularLoader
                type="indeterminate"
                :stroke="6"
              />
            </span>
          </span>
          <span
            v-show="!searchingOtherLibraries && devicesWithChannelsExist"
            data-testid="showing-all"
          >
            <span>
              <KIcon
                v-if="windowIsSmall"
                icon="wifi"
                class="wifi-svg"
              />
            </span>
            &nbsp;&nbsp;
            <span data-testid="showing-all-label">{{ injectedtr('showingAllLibraries') }}</span>
            &nbsp;&nbsp;
            <span>
              <KIcon
                v-if="!windowIsSmall"
                icon="wifi"
                class="wifi-svg"
              />
            </span>
          </span>
          <span
            v-show="!searchingOtherLibraries && !librariesAvailable"
            data-testid="no-other"
          >
            <span>
              <KIcon icon="disconnected" />
            </span>
            &nbsp;&nbsp;
            <span data-testid="no-other-label">{{ injectedtr('noOtherLibraries') }}</span>
          </span>
        </div>
      </KGridItem>
    </KGrid>

    <LanguageFilterEmptyMessage
      v-if="isLanguageFilterEmpty"
      context="channels"
      :showAllLanguages="showAllLanguages"
    />

    <h3
      v-if="!threeLibrariesOrFewer && pinnedDevicesExist && unpinnedDevicesExist"
      data-testid="pinned-label"
      class="section-heading subsection-heading"
    >
      {{ injectedtr('pinned') }}
    </h3>
    <FadeInTransitionGroup class="other-libraries-grid">
      <LibraryItem
        v-for="device in fullLibrariesToDisplay"
        :key="device['instance_id']"
        data-testid="pinned-resources"
        :device="device"
        :channels="deviceChannelsMap[device['instance_id']]"
        :channelsToDisplay="cardsToDisplay"
        :pinned="Boolean(userPinsMap[device['instance_id']])"
        @togglePin="handlePinToggle"
      />
    </FadeInTransitionGroup>

    <!-- More  -->

    <KGrid
      v-if="!threeLibrariesOrFewer && unpinnedDevicesExist"
      class="other-libraries-grid"
    >
      <KGridItem
        :layout12="{ span: 10 }"
        :layout8="{ span: 6 }"
        :layout4="{ span: 2 }"
      >
        <h3
          v-if="pinnedDevicesExist"
          data-testid="more-label"
          class="more-heading section-heading subsection-heading"
        >
          {{ injectedtr('moreLibraries') }}
        </h3>
      </KGridItem>
      <KGridItem
        :layout12="{ span: 2, alignment: 'right' }"
        :layout8="{ span: 2, alignment: 'right' }"
        :layout4="{ span: 2, alignment: 'right' }"
      >
        <KRouterLink
          appearance="raised-button"
          :text="explore$"
          :to="genExploreLibrariesPageBackLink()"
        />
      </KGridItem>
      <KGridItem
        v-for="device in unpinnedDevices.slice(0, cardsToDisplay)"
        :key="device.id"
        :layout="{ span: layoutSpan }"
      >
        <UnPinnedDevices
          data-testid="more-devices"
          :device="device"
          :channelCount="deviceChannelsMap[device.instance_id].length"
          :routeTo="genLibraryPageBackLink(device.id)"
        />
      </KGridItem>
    </KGrid>
  </div>

</template>


<script>

  import { get } from '@vueuse/core';
  import { computed } from 'vue';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
  import useCardLayoutSpan from '../../composables/useCardLayoutSpan';
  import useContentLink from '../../composables/useContentLink';
  import useDevices from '../../composables/useDevices';
  import usePinnedDevices from '../../composables/usePinnedDevices';
  import LibraryItem from '../ExploreLibrariesPage/LibraryItem';
  import FadeInTransitionGroup from '../FadeInTransitionGroup';
  import LanguageFilterEmptyMessage from '../LanguageFilterEmptyMessage';
  import UnPinnedDevices from './UnPinnedDevices';

  export default {
    name: 'OtherLibraries',
    components: {
      FadeInTransitionGroup,
      LanguageFilterEmptyMessage,
      LibraryItem,
      UnPinnedDevices,
    },
    setup() {
      const {
        isLoadingChannels,
        isLanguageFilterEmpty,
        networkDevicesWithChannels,
        keepDeviceChannelsUpdated,
        deviceChannelsMap,
      } = useDevices();
      const {
        handlePinToggle,
        fetchPinsForUser,
        pinnedDevices,
        unpinnedDevices,
        pinnedDevicesExist,
        unpinnedDevicesExist,
        userPinsMap,
      } = usePinnedDevices(networkDevicesWithChannels);
      const { windowIsSmall } = useKResponsiveWindow();
      const { genExploreLibrariesPageBackLink, genLibraryPageBackLink } = useContentLink();
      const { layoutSpan, makeComputedCardCount } = useCardLayoutSpan();

      keepDeviceChannelsUpdated();

      fetchPinsForUser();

      const devicesWithChannelsExist = computed(() => get(networkDevicesWithChannels).length > 0);
      const librariesAvailable = computed(
        () => get(devicesWithChannelsExist) || get(isLanguageFilterEmpty),
      );

      // We want to display 2 rows of cards
      // but always display at least 3 cards, if available.
      const cardsToDisplay = makeComputedCardCount(2, 3);

      const threeLibrariesOrFewer = computed(() => get(networkDevicesWithChannels).length <= 3);

      // When there are three libraries or fewer, display all libraries fully.
      const fullLibrariesToDisplay = computed(() =>
        get(threeLibrariesOrFewer)
          ? [...get(pinnedDevices), ...get(unpinnedDevices)]
          : get(pinnedDevices),
      );

      // Make this conditional, as this import does not resolve properly
      // under Jest, and causes problems.
      // eslint-disable-next-line kolibri/vue-no-undefined-string-uses
      const explore$ = coreStrings.$tr ? coreStrings.$tr('explore') : '';

      return {
        devicesWithChannelsExist,
        isLanguageFilterEmpty,
        librariesAvailable,
        deviceChannelsMap,
        searchingOtherLibraries: isLoadingChannels,
        windowIsSmall,
        fullLibrariesToDisplay,
        unpinnedDevices,
        userPinsMap,
        threeLibrariesOrFewer,
        pinnedDevicesExist,
        unpinnedDevicesExist,
        handlePinToggle,
        cardsToDisplay,
        explore$,
        genExploreLibrariesPageBackLink,
        genLibraryPageBackLink,
        layoutSpan,
      };
    },
    props: {
      injectedtr: { type: Function, required: true },
      showAllLanguages: { type: Function, required: true },
    },
    watch: {
      librariesAvailable: {
        handler() {
          this.$nextTick(this.showDevices);
        },
        immediate: true,
      },
      searchingOtherLibraries() {
        this.$nextTick(this.showDevices);
      },
    },
    methods: {
      showDevices() {
        if (this.searchingOtherLibraries) {
          return;
        }
        this.$emit('availableNetworkDevices', this.librariesAvailable);
      },
    },
  };

</script>


<style lang="scss" scoped>

  .sync-status {
    display: flex;

    span {
      display: inline-flex;
      vertical-align: bottom;
    }
  }

  .wifi-svg {
    top: 0;
    transform: scale(1.5);
  }

  .grid {
    margin: 8px;
  }

  .other-libraries-grid {
    margin-left: 0.75em;
  }

  .connection-status {
    margin-bottom: 10px;
    margin-left: -8px;
  }

  .section-heading {
    margin-left: -8px;
  }

  // Matches h1 as rendered: normalize.css's h1 rule loads after main.scss and wins
  .other-libraries-heading {
    margin-top: 0.67em;
    margin-bottom: 0.67em;
    font-size: 2em;
  }

  // Matches h2 as rendered by main.scss and browser defaults
  .subsection-heading {
    margin-top: 0.83em;
    margin-bottom: 0.83em;
    font-size: 1.17em;
  }

  .more-heading {
    margin-top: 0;
  }

</style>
