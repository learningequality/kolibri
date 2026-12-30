<template>

  <div :style="{ maxWidth: '1700px', margin: '0 auto' }">
    <!-- KModal 5.9.0 pulls focus back from any other open KModal without end -->
    <transition
      v-if="!languageModalOpen"
      name="delay-entry"
    >
      <PostSetupModalGroup
        v-if="
          !(rootNodesLoading || searchLoading) && welcomeModalVisible && !picturePasswordPending
        "
        isOnMyOwnUser
        @cancel="hideWelcomeModal"
      />
      <MeteredConnectionNotificationModal
        v-else-if="usingMeteredConnection"
        @update="value => (allowDownloadOnMeteredConnection = value)"
      />
    </transition>
    <LearnAppBarPage
      :appBarTitle="appBarTitle"
      :loading="rootNodesLoading"
      :appearanceOverrides="wrapperStyles"
      :deviceId="deviceId"
      :route="back"
    >
      <main
        ref="main"
        class="main-grid"
        tabindex="-1"
        :aria-labelledby="displayingSearchResults ? null : 'library-channels-heading'"
      >
        <!--
          The search bar precedes the h1 in the DOM. Manually overriding
          means we don't accidentally bypass the search experience entirely
          for screen reader users.
        -->
        <!-- Search header: preferences + search bar + filter pills grouped together -->
        <div
          class="search-header"
          :style="{
            backgroundColor: 'var(--tokens-surface)',
            borderColor: 'var(--palette-grey-v200)',
          }"
        >
          <LanguagePreferenceChip
            v-if="isSearchable"
            @modalToggled="open => (languageModalOpen = open)"
          />

          <LibrarySearchBar
            v-if="isSearchable"
            ref="searchBar"
            data-testid="library-search-bar"
            :deviceId="deviceId"
          />

          <HorizontalFilterPills
            v-if="!rootNodesLoading && isSearchable"
            data-testid="horizontal-filter-pills"
            @openFilters="showFilterModal = true"
            @focusLost="focusSearchBar"
          />
        </div>

        <!--
          - If search is loading, show loader.
          - If there are no search results, show channels and resumable
          content.
          - Otherwise, show search results.
        -->
        <KCircularLoader
          v-if="rootNodesLoading || searchLoading"
          class="loader"
          type="indeterminate"
          :delay="false"
        />
        <div
          v-else-if="!displayingSearchResults && !rootNodesLoading"
          data-testid="channels"
        >
          <div>
            <h1
              v-if="!isLocalLibraryEmpty || isNetworkLibraryAvailable || isLanguageFilterEmpty"
              id="library-channels-heading"
              class="channels-label"
            >
              {{ channelsLabel }}
            </h1>
            <LanguageFilterEmptyMessage
              v-if="isLanguageFilterEmpty"
              context="channels"
              :showAllLanguages="showAllLanguages"
            />
            <p
              v-else-if="isLocalLibraryEmpty && isNetworkLibraryAvailable"
              data-testid="nothing-in-lib-label"
              class="nothing-in-lib-label"
            >
              {{ coreString('nothingInLibraryLearner') }}
            </p>
            <NoResourcePage v-else-if="isLocalLibraryEmpty" />
          </div>

          <ChannelCardGroupGrid
            v-if="!isLocalLibraryEmpty"
            data-testid="channel-cards"
            class="grid"
            :contents="rootNodes"
            :deviceId="deviceId"
          />
          <!-- ResumableContentGrid mostly handles whether it renders or not internally !-->
          <!-- but we conditionalize it based on whether we are on another device's library page!-->
          <ResumableContentGrid
            v-if="!deviceId"
            data-testid="resumable-content"
            :currentCardViewStyle="currentCardViewStyle"
            @setCardStyle="style => (currentCardViewStyle = style)"
            @setSidePanelMetadataContent="content => (metadataSidePanelContent = content)"
          />
          <!-- Other Libraries -->
          <OtherLibraries
            v-if="showOtherLibraries"
            data-testid="other-libraries"
            :injectedtr="injecttr"
            :showAllLanguages="showAllLanguages"
            @availableNetworkDevices="availableNetworkDevices"
          />
        </div>

        <div v-else-if="displayingSearchResults">
          <h1 class="visuallyhidden">
            {{ learnString('learnLabel') }}
          </h1>
          <SearchResultsGrid
            data-testid="search-results"
            :allowDownloads="allowDownloads"
            :results="results"
            :moreLoading="moreLoading"
            :searchMore="searchMore"
            :currentCardViewStyle="currentCardViewStyle"
            :searchLoading="searchLoading"
            :more="more"
            @setCardStyle="style => (currentCardViewStyle = style)"
            @setSidePanelMetadataContent="content => (metadataSidePanelContent = content)"
          />
        </div>
      </main>

      <!-- All filters side panel -->
      <SearchFiltersSidePanel
        v-if="showFilterModal"
        @close="showFilterModal = false"
      />

      <!-- Side Panel for metadata -->
      <SidePanelModal
        v-if="metadataSidePanelContent && !rootNodesLoading"
        data-testid="side-panel-modal"
        alignment="right"
        :ariaLabel="metadataSidePanelContent.title"
        @closePanel="metadataSidePanelContent = null"
        @shouldFocusFirstEl="findFirstEl()"
      >
        <template
          v-if="metadataSidePanelContent.learning_activities.length"
          #header
        >
          <!-- Flex styles tested in ie11 and look good. Ensures good spacing between
              multiple chips - not a common thing but just in case -->
          <div
            v-for="activity in metadataSidePanelContent.learning_activities"
            :key="activity"
            class="side-panel-chips"
          >
            <LearningActivityChip
              class="chip"
              :kind="activity"
            />
          </div>
        </template>

        <BrowseResourceMetadata
          ref="resourcePanel"
          :content="metadataSidePanelContent"
          :showLocationsInChannel="true"
          :canDownloadExternally="canDownloadExternally && !deviceId"
        />
      </SidePanelModal>
      <TooltipTour
        v-if="tourActive && isTourActive('LibraryPage') && hasRole"
        page="LibraryPage"
        @tourEnded="endTour('LibraryPage')"
      />
    </LearnAppBarPage>
  </div>

</template>


<script>

  import { get, set, useSessionStorage } from '@vueuse/core';
  import isEmpty from 'lodash/isEmpty';
  import isEqual from 'lodash/isEqual';

  import { onBeforeUnmount, ref, watch } from 'vue';
  import { useRouter } from 'vue-router/composables';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import pluginData from 'kolibri-plugin-data';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import useUser from 'kolibri/composables/useUser';
  import useNav from 'kolibri/composables/useNav';
  import usePageTitle from 'kolibri/composables/usePageTitle';
  import { handleApiError, clearError } from 'kolibri/utils/appError';
  import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
  import { mapState } from 'vuex';
  import checkMeteredConnection from 'kolibri-common/utils/checkMeteredConnection';
  import LearningActivityChip from 'kolibri-common/components/ResourceDisplayAndSearch/LearningActivityChip.vue';
  import SidePanelModal from 'kolibri-common/components/SidePanelModal';
  import useChannels from 'kolibri-common/composables/useChannels';
  import TooltipTour from 'kolibri/components/onboarding/TooltipTour';
  import useTour from 'kolibri/composables/useTour';
  import { pageLoading } from 'kolibri-common/composables/usePageLoading';
  import { PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING } from 'kolibri-common/constants/Auth';
  import store from '../../store';
  import SearchFiltersSidePanel from '../SearchFiltersSidePanel';
  import { KolibriStudioId, PageNames } from '../../constants';
  import useCardViewStyle from '../../composables/useCardViewStyle';
  import useContentLink from '../../composables/useContentLink';
  import useCoreLearn from '../../composables/useCoreLearn';
  import useDeviceSettings from '../../composables/useDeviceSettings';
  import { currentDeviceData } from '../../composables/currentDeviceData';
  import { setCurrentDevice, StudioNotAllowedError } from '../../composables/useDevices';
  import useSearch from '../../composables/useSearch';
  import useLanguageFilter from '../../composables/useLanguageFilter';
  import useLearnerResources from '../../composables/useLearnerResources';
  import BrowseResourceMetadata from '../BrowseResourceMetadata';
  import LanguageFilterEmptyMessage from '../LanguageFilterEmptyMessage';
  import commonLearnStrings, { learnStrings } from '../commonLearnStrings';
  import ChannelCardGroupGrid from '../ChannelCardGroupGrid';
  import SearchResultsGrid from '../SearchResultsGrid';
  import LearnAppBarPage from '../LearnAppBarPage';
  import PostSetupModalGroup from '../../../../device/frontend/views/PostSetupModalGroup.vue';
  import HorizontalFilterPills from './HorizontalFilterPills';
  import LanguagePreferenceChip from './LanguagePreferenceChip';
  import LibrarySearchBar from './LibrarySearchBar';
  import MeteredConnectionNotificationModal from './MeteredConnectionNotificationModal.vue';
  import ResumableContentGrid from './ResumableContentGrid';
  import OtherLibraries from './OtherLibraries';
  import NoResourcePage from './NoResourcePage';

  const welcomeDismissalKey = 'DEVICE_WELCOME_MODAL_DISMISSED';

  export default {
    name: 'LibraryPage',
    components: {
      BrowseResourceMetadata,
      ChannelCardGroupGrid,
      SidePanelModal,
      LearningActivityChip,
      MeteredConnectionNotificationModal,
      ResumableContentGrid,
      SearchResultsGrid,
      SearchFiltersSidePanel,
      LearnAppBarPage,
      OtherLibraries,
      PostSetupModalGroup,
      NoResourcePage,
      TooltipTour,
      LanguagePreferenceChip,
      LibrarySearchBar,
      HorizontalFilterPills,
      LanguageFilterEmptyMessage,
    },
    mixins: [commonLearnStrings, commonCoreStrings],
    setup(props) {
      usePageTitle(learnStrings.learnLabel$, { hasVisibleHeading: true });
      const router = useRouter();
      const { tourActive, isTourActive, startTour, endTour, resumeTour } = useTour();
      const { isUserLoggedIn, hasRole, currentUserId } = useUser();
      const picturePasswordPending = useSessionStorage(
        PICTURE_PASSWORD_ASSIGNED_MODAL_PENDING,
        false,
      );
      const { allowDownloadOnMeteredConnection } = useDeviceSettings();
      const { windowIsSmall } = useKResponsiveWindow();
      const {
        searchTerms,
        displayingSearchResults,
        searchLoading,
        moreLoading,
        results,
        more,
        searchMore,
      } = useSearch(null, { announceResults: true });
      const { deviceName } = currentDeviceData();
      const { fetchResumableContentNodes } = useLearnerResources();

      const { topBarHeight } = useNav();
      const { canAddDownloads, canDownloadExternally } = useCoreLearn();
      const { currentCardViewStyle } = useCardViewStyle();
      const { back } = useContentLink();
      const { fetchChannels } = useChannels();
      const { baseLanguages, baseLanguageFilterParams, setLanguagePreference } =
        useLanguageFilter();

      const rootNodes = ref([]);
      const isLanguageFilterEmpty = ref(false);
      const rootNodesLoading = ref(false);
      let rootNodesStale = true;
      let requestedLanguageFilterParams = null;

      let libraryRequestId = 0;
      onBeforeUnmount(() => {
        libraryRequestId++;
      });

      function _showChannels(channels, baseurl, isCurrentRequest, isLanguageFiltered) {
        if (get(isUserLoggedIn) && !baseurl) {
          fetchResumableContentNodes();
        }
        return ContentNodeResource.list({
          parent__isnull: true,
          include_coach_content: get(hasRole),
          baseurl,
        }).then(
          channelCollection => {
            if (isCurrentRequest()) {
              const isEmptiedByFilter =
                isLanguageFiltered && !channels.length && channelCollection.length > 0;
              if (!channels.length && baseurl && !isEmptiedByFilter) {
                router.replace({ name: PageNames.LIBRARY });
                return;
              }
              set(isLanguageFilterEmpty, isEmptiedByFilter);
              // we want them to be in the same order as the channels list
              set(
                rootNodes,
                channels
                  .map(channel => {
                    const node = channelCollection.find(n => n.channel_id === channel.id);
                    if (node) {
                      // The `channel` comes with additional data that is
                      // not returned from the ContentNodeResource.
                      // Namely thumbnail, description and tagline (so far)
                      node.title = channel.name || node.title;
                      node.thumbnail = channel.thumbnail;
                      node.description = channel.tagline || channel.description;
                      return node;
                    }
                  })
                  .filter(Boolean),
              );

              _finishLibraryLoad({ stale: false });
            }
          },
          error => {
            if (!isCurrentRequest()) {
              return;
            }
            pageLoading.value = false;
            handleApiError({ error, reloadOnReconnect: true });
            set(rootNodesLoading, false);
          },
        );
      }

      function _showLibraryError(error) {
        pageLoading.value = false;
        handleApiError({ error, reloadOnReconnect: true, shouldThrow: false });
        set(rootNodesLoading, false);
      }

      function _finishLibraryLoad({ stale }) {
        rootNodesStale = stale;
        pageLoading.value = false;
        clearError();
        store.commit('SET_PAGE_NAME', PageNames.LIBRARY);
        set(rootNodesLoading, false);
      }

      function _showLibrary(baseurl, shouldResolve) {
        const languageFilterParams = get(baseLanguageFilterParams);
        requestedLanguageFilterParams = languageFilterParams;
        const isLanguageFiltered = !isEmpty(languageFilterParams);
        return fetchChannels({
          baseurl,
          include_coach_content: get(hasRole),
          ...languageFilterParams,
        })
          .then(channels => {
            if (!shouldResolve()) {
              return;
            }
            if (!channels.length && baseurl && !isLanguageFiltered) {
              router.replace({ name: PageNames.LIBRARY });
              return;
            }

            if (get(displayingSearchResults)) {
              // If currently on a route with search terms
              // just finish early and let the component handle loading
              _finishLibraryLoad({ stale: true });
              return Promise.resolve();
            }
            return _showChannels(channels, baseurl, shouldResolve, isLanguageFiltered);
          })
          .catch(error => {
            if (shouldResolve()) {
              _showLibraryError(error);
            }
          });
      }

      function showLibrary() {
        const requestId = ++libraryRequestId;
        const shouldResolve = () => requestId === libraryRequestId;
        set(rootNodesLoading, true);
        pageLoading.value = true;
        if (props.deviceId) {
          return setCurrentDevice(props.deviceId).then(
            device => {
              if (!shouldResolve()) {
                return;
              }
              const baseurl = device.base_url;
              // _showLibrary should unset the rootNodesLoading
              return _showLibrary(baseurl, shouldResolve);
            },
            error => {
              if (!shouldResolve()) {
                return;
              }
              if (error === StudioNotAllowedError) {
                router.replace({ name: PageNames.LIBRARY });
                return;
              }
              _showLibraryError(error);
            },
          );
        }
        return _showLibrary(undefined, shouldResolve);
      }

      // baseLanguageFilterParams also changes when a peer's device record loads, which
      // showLibrary already waits for.
      watch([() => props.deviceId, baseLanguages], ([deviceId], [oldDeviceId]) => {
        if (deviceId === oldDeviceId) {
          if (isEqual(get(baseLanguageFilterParams), requestedLanguageFilterParams)) {
            return;
          }
          if (get(displayingSearchResults)) {
            libraryRequestId++;
            _finishLibraryLoad({ stale: true });
            return;
          }
        }
        showLibrary();
      });

      watch(displayingSearchResults, () => {
        if (!displayingSearchResults.value && rootNodesStale && !rootNodesLoading.value) {
          showLibrary();
        }
      });

      showLibrary();

      const main = ref(null);
      const searchBar = ref(null);

      function showAllLanguages() {
        setLanguagePreference('');
        (get(searchBar) || get(main)).focus();
      }

      return {
        allowDownloadOnMeteredConnection,
        canAddDownloads,
        canDownloadExternally,
        windowIsSmall,
        searchTerms,
        displayingSearchResults,
        searchLoading,
        moreLoading,
        results,
        more,
        searchMore,
        currentCardViewStyle,
        deviceName,
        back,
        rootNodesLoading,
        rootNodes,
        isLanguageFilterEmpty,
        main,
        searchBar,
        showAllLanguages,
        pageLoading,
        isUserLoggedIn,
        hasRole,
        tourActive,
        isTourActive,
        startTour,
        endTour,
        resumeTour,
        picturePasswordPending,
        userId: currentUserId,
        topBarHeight,
      };
    },
    props: {
      deviceId: {
        type: String,
        default: null,
      },
    },
    data: function () {
      return {
        isLocalLibraryEmpty: false,
        metadataSidePanelContent: null,
        showFilterModal: false,
        languageModalOpen: false,
        usingMeteredConnection: true,
        isNetworkLibraryAvailable: false,
      };
    },
    computed: {
      isSearchable() {
        return !this.isLocalLibraryEmpty || this.isLanguageFilterEmpty || Boolean(this.deviceId);
      },
      ...mapState({
        welcomeModalVisibleState: 'welcomeModalVisible',
      }),
      allowDownloads() {
        return this.canAddDownloads && Boolean(this.deviceId);
      },
      appBarTitle() {
        return this.learnString(this.deviceId ? 'exploreLibraries' : 'learnLabel');
      },
      wrapperStyles() {
        // ImmersivePage (used when there is a deviceId) replaces its wrapper styles
        // with these overrides rather than merging them, so clear its fixed toolbar
        // ourselves. AppBarPage merges its own padding in, so nothing is needed there.
        return this.deviceId ? { paddingTop: `${this.topBarHeight}px` } : {};
      },
      welcomeModalVisible() {
        return (
          this.welcomeModalVisibleState &&
          window.localStorage.getItem(`${welcomeDismissalKey}-${this.userId}`) !== 'true'
        );
      },
      showOtherLibraries() {
        const validUser = !this.deviceId && this.isUserLoggedIn;
        if (!validUser) {
          return false;
        }
        if (!pluginData.canCheckMeteredConnection) {
          return true;
        }
        if (this.allowDownloadOnMeteredConnection) {
          return true;
        }
        return !this.usingMeteredConnection;
      },
      channelsLabel() {
        if (this.deviceId) {
          if (this.deviceId === this.studioId) {
            return this.learnString('kolibriLibrary');
          } else {
            return this.$tr('libraryOf', { device: this.deviceName });
          }
        } else {
          return this.coreString('yourLibrary');
        }
      },
      studioId() {
        return KolibriStudioId;
      },
    },
    watch: {
      rootNodes(newNodes) {
        this.isLocalLibraryEmpty = !newNodes.length;
      },
      searchTerms() {
        // On small screens the filter panel fills the viewport, hiding the
        // results it affects, so collapse it once a filter is applied. On
        // larger screens it sits beside the results and stays open.
        if (this.windowIsSmall) {
          this.showFilterModal = false;
        }
      },
      pageLoading(newVal, oldVal) {
        if (oldVal && !newVal) {
          const isTourStarted = this.resumeTour(this.userId, 'LibraryPage');
          if (isTourStarted) {
            setTimeout(() => {
              this.startTour('LibraryPage');
            }, 3000);
          }
        }
      },
    },
    created() {
      const welcomeDismissalKey = 'DEVICE_WELCOME_MODAL_DISMISSED';

      if (window.sessionStorage.getItem(`${welcomeDismissalKey}-${this.userId}`) !== 'true') {
        this.$store.commit('SET_WELCOME_MODAL_VISIBLE', true);
      }

      // parallels logic for showOtherLibraries
      if (
        !this.deviceId &&
        this.isUserLoggedIn &&
        !this.allowDownloadOnMeteredConnection &&
        pluginData.canCheckMeteredConnection
      ) {
        checkMeteredConnection().then(isMetered => {
          this.usingMeteredConnection = isMetered;
        });
      }
    },
    methods: {
      hideWelcomeModal() {
        window.localStorage.setItem(`${welcomeDismissalKey}-${this.userId}`, true);
        this.$store.commit('SET_WELCOME_MODAL_VISIBLE', false);
        this.startTour('LibraryPage');
      },
      findFirstEl() {
        this.$refs.resourcePanel.focusFirstEl();
      },
      focusSearchBar() {
        if (this.$refs.searchBar) {
          this.$refs.searchBar.focus();
        }
      },
      injecttr(...args) {
        return this.$tr(...args);
      },
      availableNetworkDevices(e) {
        this.isNetworkLibraryAvailable = e;
      },
    },
    $trs: {
      libraryOf: {
        message: 'Library of {device}',
        context: 'A header for a device Library',
      },
      /* eslint-disable kolibri/vue-no-unused-translations */
      // These are mostly used in the OtherLibraries component and passed in from here.
      otherLibraries: {
        message: 'Other libraries',
        context: 'Header for viewing other remote content Library',
      },
      searchingOtherLibrary: {
        message: 'Searching for libraries around you.',
        context: 'Connection state for showing other library',
      },
      noOtherLibraries: {
        message: 'No other libraries around you right now',
        context: 'Connection state when there is no other libraries around',
      },
      showingAllLibraries: {
        message: 'Showing all available libraries around you.',
        context: 'Connection state when the device is connected and shows other libraries',
      },
      moreLibraries: {
        message: 'More',
        context: 'Title section containing unpinned devices',
      },
      pinned: {
        message: 'Pinned',
        context: 'Sub heading for the pinned devices',
      },
      /* eslint-enable kolibri/vue-no-unused-translations */
    },
  };

</script>


<style lang="scss" scoped>

  @import '~kolibri-design-system/lib/styles/definitions';
  @import '../HybridLearningContentCard/card';

  $margin: 24px;

  .card-main-wrapper {
    @extend %dropshadow-1dp;

    position: relative;
    display: inline-flex;
    width: 100%;
    height: 130px;
    max-height: 258px;
    padding-bottom: $margin;
    vertical-align: top;
    text-decoration: none;
    border-radius: $radius;
    transition: box-shadow $core-time ease;

    &:hover {
      @extend %dropshadow-6dp;
    }

    &:focus {
      outline-width: 4px;
      outline-offset: 6px;
    }
  }

  .main-grid {
    padding: 0 24px 96px;
  }

  .channels-label {
    margin-bottom: 12px;
  }

  .nothing-in-lib-label {
    padding-top: 0;
    margin-top: 0;
  }

  .loader {
    margin-top: 60px;
  }

  .side-panel-chips {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-start;
    margin-top: 8px;
    margin-left: -8px;
  }

  .side-panel-chips::after {
    flex: auto;
    content: '';
  }

  .chip {
    margin-bottom: 8px;
    margin-left: 8px;
  }

  .search-header {
    display: flex;
    flex-direction: column;
    // Bleed the white band and its bottom divider across the page container
    // while keeping the contents aligned with the grid padding
    padding: 24px;
    margin: 0 -24px 24px;
    border-bottom: 1px solid;
  }

  .search-header > :not(:last-child) {
    margin-bottom: 16px;
  }

</style>
