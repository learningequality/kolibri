<template>

  <div>
    <div v-if="currentChannelIsCustom">
      <h1 class="visuallyhidden">
        {{ topic.title }}
      </h1>
      <CustomContentRenderer :topic="topic" />
    </div>
    <!-- appearanceOverrides overrides the default page styling -->
    <!-- by replacing it with an empty object -->
    <ImmersivePage
      v-else
      :route="back"
      :appBarTitle="barTitle"
      :appearanceOverrides="{}"
      :primary="false"
      :loading="loading"
      class="page"
    >
      <template #actions>
        <DeviceConnectionStatus
          v-if="deviceId"
          :deviceId="deviceId"
          color="white"
        />
      </template>

      <KCircularLoader
        v-if="loading"
        class="page-loader"
      />

      <div v-else>
        <!-- Header with thumbail, tagline, and search -->
        <TopicsHeader
          v-if="!windowIsSmall"
          ref="header"
          role="complementary"
          data-testid="header-breadcrumbs"
          :title="(topic && topic.title) || ''"
          :description="topic && topic.description"
          :thumbnail="topic && topic.thumbnail"
          :breadcrumbs="breadcrumbs"
        >
          <div
            class="search-header"
            :style="{ backgroundColor: 'var(--tokens-surface)' }"
          >
            <LibrarySearchBar
              ref="searchBar"
              data-testid="library-search-bar"
              :placeholder="searchPlaceholder"
              :deviceId="deviceId"
            />
            <HorizontalFilterPills
              v-if="!loading"
              data-testid="horizontal-filter-pills"
              @openFilters="showFilterModal = true"
            />
          </div>
        </TopicsHeader>

        <!-- mobile tabs (different alignment and interactions) -->
        <TopicsMobileHeader
          v-else
          :topic="topic"
        />

        <KBreadcrumbs
          v-if="breadcrumbs.length && windowIsSmall"
          data-testid="mobile-breadcrumbs"
          class="mobile-breadcrumbs"
          :items="breadcrumbs"
          :ariaLabel="learnString('channelAndFoldersLabel')"
        />

        <!-- Search header for small screens, where TopicsMobileHeader
             replaces the header that normally contains it -->
        <div
          v-if="windowIsSmall"
          class="mobile-search-header search-header"
          :style="{ backgroundColor: 'var(--tokens-surface)' }"
        >
          <LibrarySearchBar
            ref="searchBar"
            data-testid="library-search-bar"
            :placeholder="searchPlaceholder"
            :deviceId="deviceId"
          />
          <HorizontalFilterPills
            v-if="!loading"
            data-testid="horizontal-filter-pills"
            @openFilters="showFilterModal = true"
          />
        </div>

        <main class="main-content-grid">
          <TopicsPanelModal
            v-if="!!windowIsLarge && topics.length"
            ref="sidePanel"
            class="folders-sidebar"
            :topics="topics"
            :topicMore="Boolean(topicMore)"
            :topicsLoading="topicMoreLoading"
            :width="`${sidePanelWidth}px`"
            @loadMoreTopics="handleLoadMoreInTopic"
          />

          <div class="card-grid">
            <!-- Folders button on mobile / non-large screens, only when there are folders -->
            <div
              v-if="!windowIsLarge && topics.length"
              data-testid="tab-buttons"
            >
              <KButton
                icon="topic"
                data-testid="folders-button"
                class="overlay-toggle-button"
                :text="coreString('folders')"
                :primary="false"
                @click="sidePanelIsOpen = true"
              />
            </div>

            <KCircularLoader v-if="contentsLoading && !displayingSearchResults" />

            <!-- default/preview display of nested folder structure, not search -->
            <div
              v-else-if="!displayingSearchResults"
              data-testid="topics"
            >
              <LanguageFilterEmptyMessage
                v-if="isLanguageFilterEmpty"
                context="resources"
                :showAllLanguages="showAllLanguages"
              />

              <!-- Rows of cards and links / show more for each Topic -->
              <template v-for="(c, i) in contentsForDisplay">
                <hr
                  v-if="!c.children && i > 0"
                  :key="'divider_' + i"
                  class="divider"
                >
                <TopicSubsection
                  v-if="c.children"
                  :key="c.id"
                  :topic="c"
                  :subTopicLoading="c.id === subTopicLoading"
                  :gridType="gridType"
                  :allowDownloads="allowDownloads"
                  @showMore="handleShowMore"
                  @loadMoreInSubtopic="handleLoadMoreInSubtopic"
                  @toggleInfoPanel="toggleInfoPanel"
                />
                <LibraryAndChannelBrowserMainContent
                  v-else
                  :key="'grid_' + i"
                  :allowDownloads="allowDownloads"
                  data-testid="search-results"
                  :contents="c"
                  :gridType="gridType"
                  currentCardViewStyle="card"
                  @toggleInfoPanel="toggleInfoPanel"
                />
              </template>

              <div
                v-if="topicMore"
                class="end-button-block"
              >
                <KButton
                  v-if="!topicMoreLoading"
                  :text="coreString('viewMoreAction')"
                  appearance="raised-button"
                  :disabled="topicMoreLoading"
                  @click="handleLoadMoreInTopic"
                />
                <KCircularLoader v-else />
              </div>
            </div>

            <KCircularLoader v-else-if="searchLoading" />
            <!-- search results -->
            <!-- TODO: Should card preference be permitted in Topics page as well? At least for
                search results? -->
            <SearchResultsGrid
              v-else
              data-testid="search-results"
              :allowDownloads="allowDownloads"
              :currentCardViewStyle="currentSearchCardViewStyle"
              :hideCardViewToggle="true"
              :results="results"
              :moreLoading="moreLoading"
              :searchMore="searchMore"
              :searchLoading="searchLoading"
              :more="more"
              @setCardStyle="style => (currentSearchCardViewStyle = style)"
              @setSidePanelMetadataContent="content => (metadataSidePanelContent = content)"
            />
          </div>
        </main>

        <!-- Mobile/non-large folders overlay: TopicsPanelModal is itself a
             SidePanelModal at this breakpoint, so render it directly -->
        <TopicsPanelModal
          v-if="!windowIsLarge && sidePanelIsOpen && topics.length"
          ref="embeddedPanel"
          :topics="topics"
          :topicMore="Boolean(topicMore)"
          :topicsLoading="topicMoreLoading"
          @loadMoreTopics="handleLoadMoreInTopic"
          @close="sidePanelIsOpen = false"
        />

        <!-- All filters side panel -->
        <SearchFiltersSidePanel
          v-if="showFilterModal"
          :showChannels="false"
          @close="showFilterModal = false"
        />
      </div>

      <!-- Side panel for showing the information of selected content with a link to view it -->
      <SidePanelModal
        v-if="metadataSidePanelContent"
        alignment="right"
        :ariaLabel="metadataSidePanelContent.title"
        @closePanel="metadataSidePanelContent = null"
        @shouldFocusFirstEl="findFirstEl()"
      >
        <template #header>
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
    </ImmersivePage>
  </div>

</template>


<script>

  import { get, set } from '@vueuse/core';
  import isArray from 'lodash/isArray';
  import isEmpty from 'lodash/isEmpty';
  import isEqual from 'lodash/isEqual';
  import lodashSet from 'lodash/set';
  import lodashGet from 'lodash/get';
  import KBreadcrumbs from 'kolibri-design-system/lib/KBreadcrumbs';
  import { computed, onBeforeUnmount, ref, watch } from 'vue';
  import { useRouter } from 'vue-router/composables';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import useUser from 'kolibri/composables/useUser';
  import { handleApiError, clearError } from 'kolibri/utils/appError';
  import { ContentNodeKinds } from 'kolibri/constants';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import { createTranslator } from 'kolibri/utils/i18n';
  import usePageTitle from 'kolibri/composables/usePageTitle';
  import Modalities from 'kolibri-constants/Modalities';
  import ImmersivePage from 'kolibri/components/pages/ImmersivePage';
  import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
  import plugin_data from 'kolibri-plugin-data';
  import LearningActivityChip from 'kolibri-common/components/ResourceDisplayAndSearch/LearningActivityChip.vue';
  import SidePanelModal from 'kolibri-common/components/SidePanelModal';
  import useChannels from 'kolibri-common/composables/useChannels';
  import { searchAndFilterStrings } from 'kolibri-common/strings/searchAndFilterStrings';
  import SearchFiltersSidePanel from '../SearchFiltersSidePanel';
  import store from '../../store';
  import { PageNames } from '../../constants';
  import useSearch from '../../composables/useSearch';
  import useContentLink from '../../composables/useContentLink';
  import useLanguageFilter from '../../composables/useLanguageFilter';
  import useContentNodeProgress from '../../composables/useContentNodeProgress';
  import useCoreLearn from '../../composables/useCoreLearn';
  import { setCurrentDevice, StudioNotAllowedError } from '../../composables/useDevices';
  import useDownloadRequests from '../../composables/useDownloadRequests';
  import LibraryAndChannelBrowserMainContent from '../LibraryAndChannelBrowserMainContent';
  import BrowseResourceMetadata from '../BrowseResourceMetadata';
  import CustomContentRenderer from '../ChannelRenderer/CustomContentRenderer';
  import LanguageFilterEmptyMessage from '../LanguageFilterEmptyMessage';
  import SearchResultsGrid from '../SearchResultsGrid';
  import DeviceConnectionStatus from '../DeviceConnectionStatus.vue';
  import commonLearnStrings from '../commonLearnStrings';
  import LibrarySearchBar from '../LibraryPage/LibrarySearchBar';
  import HorizontalFilterPills from '../LibraryPage/HorizontalFilterPills';
  import TopicsHeader from './TopicsHeader';
  import TopicsMobileHeader from './TopicsMobileHeader';
  import TopicSubsection from './TopicSubsection';
  import TopicsPanelModal from './TopicsPanelModal';

  function _handleRootTopic(topic, currentChannel) {
    const isRoot = !topic.parent;
    if (isRoot) {
      topic.description = currentChannel.description;
      topic.tagline = currentChannel.tagline;
      topic.thumbnail = currentChannel.thumbnail;
    }
    return isRoot;
  }

  function _getChildren(id, topic, skip) {
    let children = topic?.children?.results || [];
    let skipped = false;
    // If there is only one child, and that child is a topic, then display that instead
    while (skip && children.length === 1 && !children[0].is_leaf) {
      topic = children[0];
      children = topic.children?.results || [];
      skipped = true;
      id = topic.id;
    }
    return {
      children,
      skipped,
      id,
    };
  }

  export const pageTitleStrings = createTranslator('TopicsPage', {
    documentTitleForChannel: {
      message: 'Folders - { channelTitle }',
      context:
        'A folder is a collection of resources and other subfolders within a channel. This string indicates the folders grouped under a specific channel.',
    },
  });

  export default {
    name: 'TopicsPage',
    components: {
      KBreadcrumbs,
      TopicsHeader,
      LibraryAndChannelBrowserMainContent,
      CustomContentRenderer,
      SearchFiltersSidePanel,
      SidePanelModal,
      LearningActivityChip,
      BrowseResourceMetadata,
      SearchResultsGrid,
      LibrarySearchBar,
      HorizontalFilterPills,
      TopicsMobileHeader,
      TopicSubsection,
      TopicsPanelModal,
      ImmersivePage,
      DeviceConnectionStatus,
      LanguageFilterEmptyMessage,
    },
    mixins: [commonCoreStrings, commonLearnStrings],
    setup(props) {
      const { canAddDownloads, canDownloadExternally } = useCoreLearn();
      const router = useRouter();
      const topic = ref(null);
      const searchScope = ref(null);
      const {
        searchTerms,
        displayingSearchResults,
        searchLoading,
        moreLoading,
        results,
        more,
        searchMore,
        currentRoute,
      } = useSearch(searchScope);
      const { back, genContentLinkKeepCurrentBackLink } = useContentLink();
      const { baseLanguages, baseLanguageFilterParams, replaceRouteLanguages } =
        useLanguageFilter();
      const { windowBreakpoint, windowIsLarge, windowIsSmall } = useKResponsiveWindow();
      const { channelsMap, fetchChannels } = useChannels();
      const { fetchContentNodeProgress, fetchContentNodeTreeProgress } = useContentNodeProgress();
      const { isUserLoggedIn, hasRole, isLearnerOnlyImport } = useUser();
      const { fetchUserDownloadRequests } = useDownloadRequests(store);

      const isRoot = ref(false);
      const channel = ref(null);
      const contents = ref([]);
      const loading = ref(true);
      const contentsLoading = ref(false);
      const sidePanelIsOpen = ref(false);

      const channelTitle = computed(() => channel.value?.name || '');

      usePageTitle(
        () =>
          isRoot.value
            ? pageTitleStrings.documentTitleForChannel$({ channelTitle: channelTitle.value })
            : [topic.value?.title, channelTitle.value],
        { hasVisibleHeading: true },
      );

      const _getAllDescendantChildren = topic => {
        const contentnode_id__in = [];
        const children = topic.children ? topic.children.results : [];
        for (const child of children) {
          if (child.kind === ContentNodeKinds.TOPIC) {
            contentnode_id__in.push(..._getAllDescendantChildren(child));
          } else {
            contentnode_id__in.push(child.id);
          }
        }
        return contentnode_id__in;
      };

      const fetchRemoteBrowsingContentNodeUserData = topic => {
        if (get(isUserLoggedIn) && props.deviceId) {
          const contentnode_id__in = _getAllDescendantChildren(topic);
          if (contentnode_id__in.length) {
            if (get(canAddDownloads)) {
              fetchUserDownloadRequests({ contentnode_id__in });
            }
            fetchContentNodeProgress({ ids: contentnode_id__in });
          }
        }
      };

      let topicRequestId = 0;
      onBeforeUnmount(() => {
        topicRequestId++;
      });

      function _handleTopicRedirect(route, children, id, skipped) {
        if (!children.some(c => !c.is_leaf) && route.name !== PageNames.TOPICS_TOPIC_SEARCH) {
          // if there are no children which are not leaf nodes (i.e. they have children themselves)
          // which is equivalent to saying that all children are leaf nodes
          // then redirect to search results
          router.replace({
            name: PageNames.TOPICS_TOPIC_SEARCH,
            params: { ...route.params, id },
            query: route.query,
          });
        } else if (skipped) {
          // If we have skipped down the topic tree, replace to the new top level topic
          router.replace({ name: route.name, params: { ...route.params, id }, query: route.query });
          return true;
        }
      }

      let requestedLanguageFilterParams = null;

      function currentTopicRequestCheck() {
        const requestId = topicRequestId;
        return () => requestId === topicRequestId;
      }

      function _fetchTopic({ id, params, languageFilterParams }) {
        return ContentNodeResource.fetchTree({
          id,
          params: { ...params, ...languageFilterParams },
        }).catch(error => {
          if (isEmpty(languageFilterParams) || error.response?.status !== 404) {
            throw error;
          }
          return ContentNodeResource.retrieve(id, { params }).then(node => ({
            ...node,
            children: { results: [], more: null },
          }));
        });
      }

      function _loadTopicsTopic({ baseurl, shouldResolve, isRefetch }) {
        let id = props.id;
        const route = currentRoute();
        const skip = !isRefetch && route.query && route.query.skip === 'true';
        const params = {
          include_coach_content: get(hasRole),
          // Only hide COURSE from Learners in the library view. On a learn-only
          // device the learner is also the admin of their own device, so a role
          // there does not mean courses should be surfaced to them.
          exclude_modalities: get(hasRole) && !get(isLearnerOnlyImport) ? null : Modalities.COURSE,
          baseurl,
        };
        const languageFilterParams = get(baseLanguageFilterParams);
        requestedLanguageFilterParams = languageFilterParams;
        if (get(isUserLoggedIn) && !baseurl) {
          fetchContentNodeTreeProgress({ id, params: { ...params, ...languageFilterParams } });
        }
        return Promise.all([
          _fetchTopic({ id, params, languageFilterParams }),
          fetchChannels({ baseurl }),
        ]).then(([fetchedTopic]) => {
          if (shouldResolve()) {
            const currentChannel = get(channelsMap)[fetchedTopic.channel_id];
            if (!currentChannel) {
              router.replace({ name: PageNames.CONTENT_UNAVAILABLE });
              return;
            }

            const rootTopic = _handleRootTopic(fetchedTopic, currentChannel);

            const childrenResults = _getChildren(id, fetchedTopic, skip);

            const { children, skipped } = childrenResults;

            id = childrenResults.id;

            const isEmptiedByFilter = !isEmpty(languageFilterParams) && !children.length;
            const redirectedToNewTopic =
              !isRefetch &&
              !isEmptiedByFilter &&
              _handleTopicRedirect(route, children, id, skipped);

            if (redirectedToNewTopic) {
              // If we have encountered the skip logic, we need to reload the topic
              // with the new id, which will be triggered by our watch statement below
              // so we can just return here
              return;
            }

            fetchRemoteBrowsingContentNodeUserData(fetchedTopic);

            set(isRoot, rootTopic);

            set(contents, children);

            set(topic, fetchedTopic);

            if (!get(searchScope)) {
              set(searchScope, fetchedTopic);
            }

            set(channel, currentChannel);

            set(loading, false);
            set(contentsLoading, false);
            clearError();
          }
        });
      }

      function showTopicsTopic() {
        const requestId = ++topicRequestId;
        const shouldResolve = () => requestId === topicRequestId;
        const route = currentRoute();
        store.commit('SET_PAGE_NAME', route.name);
        const isRefetch = Boolean(get(topic));
        if (isRefetch) {
          set(contentsLoading, true);
        } else {
          set(loading, true);
          set(searchScope, null);
          set(channel, null);
          set(isRoot, false);
        }
        set(contents, []);
        set(sidePanelIsOpen, false);
        let promise;
        if (props.deviceId) {
          promise = setCurrentDevice(props.deviceId).then(device => {
            if (!shouldResolve()) {
              return;
            }
            const baseurl = device.base_url;
            return _loadTopicsTopic({ baseurl, shouldResolve, isRefetch });
          });
        } else {
          promise = _loadTopicsTopic({ shouldResolve, isRefetch });
        }
        return promise.catch(error => {
          if (shouldResolve()) {
            set(loading, false);
            set(contentsLoading, false);
            if (
              error === StudioNotAllowedError ||
              (error.response && error.response.status === 410)
            ) {
              router.replace({ name: PageNames.LIBRARY });
              return;
            }
            handleApiError({ error, reloadOnReconnect: true, shouldThrow: false });
          }
        });
      }

      watch(
        [() => props.id, () => props.deviceId, baseLanguages],
        ([id, deviceId], [oldId, oldDeviceId]) => {
          if (id !== oldId || deviceId !== oldDeviceId) {
            set(topic, null);
          } else if (isEqual(get(baseLanguageFilterParams), requestedLanguageFilterParams)) {
            return;
          }
          showTopicsTopic();
        },
      );
      showTopicsTopic();

      const searchBar = ref(null);

      function showAllLanguages() {
        replaceRouteLanguages('');
        get(searchBar).focus();
      }

      const { searchInFolder$ } = searchAndFilterStrings;

      return {
        fetchRemoteBrowsingContentNodeUserData,
        canAddDownloads,
        canDownloadExternally,
        searchTerms,
        displayingSearchResults,
        searchLoading,
        moreLoading,
        results,
        more,
        searchMore,
        searchInFolder$,
        back,
        genContentLinkKeepCurrentBackLink,
        windowBreakpoint,
        windowIsLarge,
        windowIsSmall,
        channelTitle,
        topic,
        contents,
        isUserLoggedIn,
        fetchContentNodeTreeProgress,
        loading,
        contentsLoading,
        baseLanguageFilterParams,
        currentTopicRequestCheck,
        searchBar,
        showAllLanguages,
        sidePanelIsOpen,
        handleApiError,
      };
    },
    props: {
      deviceId: {
        type: String,
        default: null,
      },
      // Our linting doesn't detect usage in the setup function yet.
      // eslint-disable-next-line vue/no-unused-properties
      id: {
        type: String,
        required: true,
      },
      subtopic: {
        type: String,
        default: null,
      },
    },
    data: function () {
      return {
        metadataSidePanelContent: null,
        expandedTopics: {},
        subTopicLoading: null,
        topicMoreLoading: false,
        currentSearchCardViewStyle: 'card',
        showFilterModal: false,
      };
    },
    computed: {
      allowDownloads() {
        return this.isUserLoggedIn && this.canAddDownloads && Boolean(this.deviceId);
      },
      barTitle() {
        return this.deviceId
          ? this.learnString('exploreLibraries')
          : (this.topic && this.topic.title) || '';
      },
      breadcrumbs() {
        if (!this.topic || !this.topic.ancestors) {
          return [];
        }
        return [
          ...this.topic.ancestors.map(({ title, id }, index) => {
            const link = this.genContentLinkKeepCurrentBackLink(id, false);
            // To allow navigating to a specific topic under the breadcrumb
            // without following the normal skip logic, add a special query
            // parameter to signal that we do not want to skip.
            lodashSet(link, ['query', 'skip'], 'false');
            return {
              // Use the channel name just in case the root node does not have a title.
              text: index === 0 ? this.channelTitle : title,
              link,
            };
          }),
          { text: this.topic.ancestors.length ? this.topic.title : this.channelTitle },
        ];
      },
      childrenToDisplay() {
        return this.windowBreakpoint === 2 || this.windowBreakpoint > 4 ? 4 : 3;
      },
      gridType() {
        return 1;
      },
      topics() {
        return this.contents
          .filter(content => content.kind === ContentNodeKinds.TOPIC)
          .filter(t => t.children && t.children.results.length);
      },
      contentsForDisplay() {
        return this.contents
          .filter(
            c =>
              (this.subTopicId ? c.id === this.subTopicId : true) &&
              (c.kind !== ContentNodeKinds.TOPIC || (c.children && c.children.results.length)),
          )
          .reduce((arr, c) => {
            // Reduce the list to objects representing topics,
            // and arrays representing runs of resources positioned between them.
            if (c.kind !== ContentNodeKinds.TOPIC) {
              const lastEntry = arr.slice(-1)[0];
              // The final entry is either undefined or not an array
              // so we have to create a new array for this run of resources
              if (!lastEntry || !isArray(lastEntry)) {
                return [...arr, [c]];
              }
              // Otherwise, just add this to the existing array to add to
              // the ongoing run of resources.
              return [...arr.slice(0, -1), [...lastEntry, c]];
            }
            let topicChildren = c.children.results;
            const prefixTitles = [];
            while (topicChildren.length === 1 && !topicChildren[0].is_leaf) {
              // If the topic has only one child, and that child is also a topic
              // we should collapse the topics to display the child topic instead.
              prefixTitles.push(c.title);
              c = topicChildren[0];
              topicChildren = c.children ? c.children.results : [];
            }
            c.prefixTitles = prefixTitles;
            let childrenToDisplay;
            topicChildren = c.children ? c.children.results : [];
            if (this.subTopicId || this.topics.length === 1) {
              // If we are in a subtopic display, we should only be displaying this topic
              // so don't bother checking if the ids match.
              // Alternatively, if there is only one topic, we should display all of its children.
              childrenToDisplay = topicChildren.length;
            } else if (this.expandedTopics[c.id]) {
              // If topic is expanded show three times as many children.
              childrenToDisplay = this.childrenToDisplay * 3;
            } else {
              childrenToDisplay = this.childrenToDisplay;
            }
            const children = topicChildren.slice(0, childrenToDisplay);
            // showMore is whether we should show more inline
            const showMore =
              !this.subTopicId &&
              this.topics.length != 1 &&
              topicChildren.length > this.childrenToDisplay &&
              !this.expandedTopics[c.id];

            // viewMore is the 'more' object that will be used to load more items from this topic.
            const viewMore = c.children ? c.children.more : null;

            // viewAll is a flag + link object to link to a subpage which shows all initially
            // loaded topics content
            const viewAll =
              !this.subTopicId && (topicChildren.length > childrenToDisplay || viewMore)
                ? {
                  ...this.$route,
                  name: PageNames.TOPICS_TOPIC,
                  params: {
                    ...this.$route.params,
                    subtopic: c.id,
                  },
                }
                : null;
            // Having processed the topic, just add it to the end of the array.
            return [
              ...arr,
              {
                ...c,
                viewAll,
                children,
                showMore,
                viewMore,
              },
            ];
          }, []);
      },
      isLanguageFilterEmpty() {
        return (
          Boolean(this.topic) &&
          !isEmpty(this.baseLanguageFilterParams) &&
          !this.contentsForDisplay.length &&
          !this.topicMore
        );
      },
      subTopicId() {
        return this.subtopic;
      },
      currentChannelIsCustom() {
        if (
          plugin_data.enableCustomChannelNav &&
          this.topic &&
          lodashGet(this.topic, ['options', 'modality']) === 'CUSTOM_NAVIGATION'
        ) {
          return true;
        }
        return false;
      },
      sidePanelWidth() {
        if (!this.windowIsLarge || !this.topics.length) {
          return 0;
        }
        return 234;
      },
      searchPlaceholder() {
        if (this.topic && this.topic.title) {
          return this.searchInFolder$({ folder: this.topic.title });
        }
        return '';
      },
      topicMore() {
        return this.topic && this.topic.children && this.topic.children.more;
      },
    },
    watch: {
      subTopicId(newValue, oldValue) {
        if (newValue && newValue !== oldValue) {
          this.handleLoadMoreInSubtopic(newValue);
        }
      },
      searchTerms(newVal, oldVal) {
        // On small screens the filter panel fills the viewport, hiding the
        // results it affects, so collapse it once a filter is applied. On
        // larger screens it sits beside the results and stays open.
        if (this.windowIsSmall && !isEqual(newVal, oldVal)) {
          this.showFilterModal = false;
        }
      },
      metadataSidePanelContent() {
        if (this.metadataSidePanelContent) {
          // Ensure the content underneath isn't scrolled - unset this when destroyed
          document.documentElement.style.position = 'fixed';
          return;
        }
        document.documentElement.style.position = '';
      },
    },
    beforeDestroy() {
      // Unsetting possible change in metadataSidePanelContent watcher
      // to avoid leaving `fixed` position
      document.documentElement.style.position = '';
    },
    created() {
      if (this.subTopicId) {
        this.handleLoadMoreInSubtopic(this.subTopicId);
      }
    },
    methods: {
      toggleInfoPanel(content) {
        this.metadataSidePanelContent = content;
      },
      handleShowMore(topicId) {
        this.expandedTopics = {
          ...this.expandedTopics,
          [topicId]: true,
        };
      },
      loadMoreContents(parentId) {
        const parentIndex = this.contents.findIndex(p => p.id === parentId);
        const parent = parentIndex > -1 ? this.contents[parentIndex] : null;
        const more = parent && parent.children && parent.children.more;
        if (more) {
          if (this.isUserLoggedIn && !this.deviceId) {
            this.fetchContentNodeTreeProgress(more);
          }
          const isTopicCurrent = this.currentTopicRequestCheck();
          const isCurrentRequest = () => isTopicCurrent() && parent.children.more === more;
          return ContentNodeResource.fetchTree(more)
            .then(data => {
              if (!isCurrentRequest()) {
                return;
              }
              const { results = [], more: nextMore = null } = data.children || {};
              const child = this.contents[parentIndex];
              child.children.results = child.children.results.concat(results);
              child.children.more = nextMore;
              this.contents = [
                ...this.contents.slice(0, parentIndex),
                child,
                ...this.contents.slice(parentIndex + 1),
              ];
              this.fetchRemoteBrowsingContentNodeUserData(data);
            })
            .catch(err => {
              if (isCurrentRequest()) {
                this.handleApiError({ error: err });
              }
            });
        }
        return Promise.resolve();
      },
      handleLoadMoreInSubtopic(topicId) {
        this.subTopicLoading = topicId;
        this.loadMoreContents(topicId).then(() => {
          if (this.subTopicLoading === topicId) {
            this.subTopicLoading = null;
          }
        });
      },
      loadMoreTopics() {
        const more = this.topic.children.more;
        if (more) {
          if (this.isUserLoggedIn && !this.deviceId) {
            this.fetchContentNodeTreeProgress(more);
          }
          const isCurrentRequest = this.currentTopicRequestCheck();
          return ContentNodeResource.fetchTree(more)
            .then(data => {
              if (!isCurrentRequest()) {
                return;
              }
              const { results = [], more: nextMore = null } = data.children || {};
              this.contents = this.contents.concat(results);
              this.topic = {
                ...this.topic,
                children: {
                  results: [...this.topic.children.results, ...results],
                  more: nextMore,
                },
              };
              this.fetchRemoteBrowsingContentNodeUserData(data);
            })
            .catch(err => {
              if (isCurrentRequest()) {
                this.handleApiError({ error: err });
              }
            });
        }
      },
      handleLoadMoreInTopic() {
        this.topicMoreLoading = true;
        this.loadMoreTopics().then(() => {
          this.topicMoreLoading = false;
        });
      },
      findFirstEl() {
        if (this.$refs.embeddedPanel) {
          this.$refs.embeddedPanel.focusFirstEl();
        } else {
          this.$refs.resourcePanel.focusFirstEl();
        }
      },
    },
  };

</script>


<style lang="scss" scoped>

  $toolbar-height: 70px;

  .page {
    position: relative;
    width: 100%;
    min-height: calc(100vh - #{$toolbar-height});
  }

  .folders-sidebar {
    flex-shrink: 0;
  }

  .main-content-grid {
    position: relative;
    top: 70px;
    display: flex;
    gap: 24px;
  }

  .card-grid {
    flex: 1;
    min-width: 0;
    padding: 24px 24px 96px 0;
  }

  .main-content-grid > .card-grid:only-child {
    padding-left: 24px;
  }

  .mobile-breadcrumbs {
    margin: 16px 24px 0;
  }

  .text {
    max-width: 920px;
  }

  /deep/.card-thumbnail-wrapper {
    max-width: 100%;
    height: 110px;
  }

  .results-title {
    display: inline-block;
    margin-bottom: 24px;
  }

  .results-header-group {
    margin-bottom: 24px;
  }

  .filter-action-button {
    display: inline-block;
    margin: 4px;
    margin-left: 8px;
  }

  .overlay-toggle-button {
    margin: 16px 16px 16px 0;
  }

  .end-button-block {
    width: 100%;
    padding-bottom: 16px;
    margin-top: 16px;
    text-align: center;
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

  .page-loader {
    top: $toolbar-height;
    padding-top: 16px;
  }

  .divider {
    margin-bottom: 24px;
  }

  .search-header {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 16px 0;
  }

  .mobile-search-header {
    // Same app-bar offset as TopicsMobileHeader and .main-content-grid
    position: relative;
    top: 70px;
    padding: 16px;
  }

  /deep/ .activities-wrapper {
    grid-template-columns: repeat(auto-fit, minmax(80px, 1fr));
  }

  /deep/ .btn-activity {
    width: 80px;
    height: 80px;
  }

</style>
