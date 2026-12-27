<template>

  <KPageContainer :style="containerStyle">
    <h2 class="section-heading">{{ $tr('syncData') }}</h2>
    <p>
      <KButton
        appearance="basic-link"
        :text="$tr('learnMore')"
        @click="displayModal(Modals.PRIVACY)"
      />
    </p>

    <CoreTable>
      <template #headers>
        <th>{{ $tr('facility') }}</th>
      </template>
      <template #tbody>
        <tbody>
          <tr v-if="selectedFacility">
            <td>
              <FacilityNameAndSyncStatus
                :facility="selectedFacility"
                :isSyncing="isSyncing"
                :syncTaskHasFailed="syncHasFailed"
                :goToRoute="manageSyncRoute"
              />
            </td>
            <td
              :style="tableCellStyle"
              class="button-col"
            >
              <KButtonGroup style="margin-top: 12px; overflow: visible;">
                <KButton
                  appearance="raised-button"
                  :text="$tr('sync')"
                  :disabled="isSyncing"
                  @click="displayModal(Modals.SYNC_FACILITY)"
                />
                <KIconButton
                  ref="moreOptionsButton"
                  data-testid="moreOptionsButton"
                  icon="optionsHorizontal"
                  :tooltip="coreString('optionsLabel')"
                  :ariaLabel="coreString('optionsLabel')"
                  :disabled="isSyncing"
                  @click="toggleMenu"
                />
                <CoreMenu
                  v-show="isMenuOpen"
                  ref="menu"
                  class="menu"
                  :raised="true"
                  :isOpen="isMenuOpen"
                  :containFocus="true"
                  @close="closeMenu"
                  @shouldFocusFirstEl="findFirstEl()"
                >
                  <template #options>
                    <CoreMenuOption
                      class="menu-option"
                      :label="coreString('manageSyncAction')"
                      @select="manageSyncAction()"
                    />
                    <CoreMenuOption
                      class="menu-option"
                      :label="$tr('register')"
                      @select="handleRegister()"
                    />
                  </template>
                </CoreMenu>
              </KButtonGroup>
            </td>
          </tr>
        </tbody>
      </template>
    </CoreTable>
    <PrivacyModal
      v-if="modalShown === Modals.PRIVACY"
      @cancel="closeModal"
    />

    <RegisterFacilityModal
      v-if="modalShown === Modals.REGISTER_FACILITY"
      :displaySkipOption="false"
      @success="handleValidateSuccess"
      @cancel="closeModal"
      @skip="handleKDPSync"
    />
    <ConfirmationRegisterModal
      v-if="modalShown === Modals.CONFIRMATION_REGISTER"
      :targetFacility="selectedFacility"
      :projectName="kdpProject.name"
      :token="kdpProject.token"
      @success="handleConfirmationSuccess"
      @cancel="closeModal"
    />

    <SyncFacilityModalGroup
      v-if="modalShown === Modals.SYNC_FACILITY"
      :facilityForSync="selectedFacility"
      @close="closeModal"
      @syncKDP="handleKDPSync"
      @syncPeer="handlePeerSync"
    />
  </KPageContainer>

</template>


<script>

  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import CoreTable from 'kolibri/components/CoreTable';
  import FacilityNameAndSyncStatus from 'kolibri-common/components/syncComponentSet/FacilityNameAndSyncStatus';
  import ConfirmationRegisterModal from 'kolibri-common/components/syncComponentSet/ConfirmationRegisterModal';
  import RegisterFacilityModal from 'kolibri-common/components/syncComponentSet/RegisterFacilityModal';
  import SyncFacilityModalGroup from 'kolibri-common/components/syncComponentSet/SyncFacilityModalGroup';
  import commonSyncElements from 'kolibri-common/mixins/commonSyncElements';
  import TaskResource from 'kolibri/apiResources/TaskResource';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import CoreMenu from 'kolibri/components/CoreMenu';
  import CoreMenuOption from 'kolibri/components/CoreMenu/CoreMenuOption';
  import {
    runEndedSince,
    taskDisplayStatus,
    TaskStatuses,
  } from 'kolibri-common/utils/syncTaskUtils';
  import { SyncPageNames } from 'kolibri-common/components/SyncSchedule/constants';
  import useFacility from 'kolibri-common/composables/useFacility';
  import PrivacyModal from './PrivacyModal';

  const Modals = Object.freeze({
    SYNC_FACILITY: 'SYNC_FACILITY',
    CONFIRMATION_REGISTER: 'CONFIRMATION_REGISTER',
    REGISTER_FACILITY: 'REGISTER_FACILITY',
    PRIVACY: 'PRIVACY',
  });

  export default {
    name: 'SyncInterface',
    components: {
      CoreTable,
      PrivacyModal,
      FacilityNameAndSyncStatus,
      RegisterFacilityModal,
      ConfirmationRegisterModal,
      SyncFacilityModalGroup,
      CoreMenu,
      CoreMenuOption,
    },
    mixins: [commonSyncElements, commonCoreStrings],
    setup() {
      const { windowIsLarge, windowIsMedium, windowIsSmall } = useKResponsiveWindow();
      const { facilityId, fetchFacilityConfig, fetchFacility, selectedFacility } = useFacility();
      return {
        facilityId,
        selectedFacility,
        windowIsLarge,
        windowIsMedium,
        windowIsSmall,
        fetchFacility,
        fetchFacilityConfig,
      };
    },
    data() {
      return {
        kdpProject: null, // { name, token }
        modalShown: null,
        syncTaskId: '',
        syncTaskLastFinished: null,
        isSyncing: false,
        syncHasFailed: false,
        Modals,
        isMenuOpen: false,
      };
    },
    computed: {
      manageSyncRoute() {
        return {
          name: SyncPageNames.MANAGE_SYNC_SCHEDULE,
          params: {
            facility_id: this.facilityId,
          },
        };
      },
      containerStyle() {
        if (this.windowIsMedium || this.windowIsLarge) {
          return {
            height: '300px',
            overflow: 'visible',
            marginBottom: '24px',
          };
        }
        return {
          marginBottom: '24px',
        };
      },
      tableCellStyle() {
        if (this.windowIsSmall || this.windowIsMedium) {
          return {
            padding: '8px 4px 4px',
            maxWidth: '180px',
          };
        } else {
          return {
            maxWidth: '100px',
          };
        }
      },
    },
    beforeDestroy() {
      this.syncTaskId = '';
    },
    methods: {
      manageSyncAction() {
        this.$router.push(this.manageSyncRoute);
      },
      closeModal() {
        this.modalShown = null;
      },
      displayModal(modal) {
        this.modalShown = modal;
      },
      pollSyncTask() {
        // Like facilityTaskQueue, just keep polling until component is destroyed
        TaskResource.retrieve(this.syncTaskId).then(task => {
          if (runEndedSince(task, this.syncTaskLastFinished)) {
            this.isSyncing = false;
            // Clearing a repeating row would delete the facility's sync
            // schedule, and it is briefly clearable between the run ending and
            // the re-schedule that requeues it.
            if (task.clearable && task.repeat === 0) {
              TaskResource.clear(this.syncTaskId);
            }
            this.syncTaskId = '';
            const status = taskDisplayStatus(task);
            if (status === TaskStatuses.FAILED) {
              this.syncHasFailed = true;
            } else if (status === TaskStatuses.COMPLETED) {
              this.syncHasFailed = false;
              this.fetchFacility();
            }
          } else if (this.syncTaskId) {
            setTimeout(() => {
              this.pollSyncTask();
            }, 2000);
          }
        });
      },
      handleValidateSuccess({ name, token }) {
        this.kdpProject = { name, token };
        this.displayModal(Modals.CONFIRMATION_REGISTER);
      },
      handleConfirmationSuccess(payload) {
        this.$store.commit('manageCSV/SET_REGISTERED', payload);
        this.fetchFacilityConfig();
        this.closeModal();
      },
      handleSyncFacilitySuccess(task) {
        this.isSyncing = true;
        this.syncTaskId = task.id;
        // A manual sync may land on an existing schedule, which already carries
        // the previous run's snapshot; the run we started is what changes it.
        this.syncTaskLastFinished = task.last_finished_datetime;
        this.pollSyncTask();
      },
      handleSyncFacilityFailure() {
        this.syncHasFailed = true;
      },
      handleRegister() {
        this.closeMenu();
        this.displayModal(Modals.REGISTER_FACILITY);
      },
      handleKDPSync() {
        this.closeModal();
        this.startKdpSyncTask(this.facilityId)
          .then(task => {
            this.handleSyncFacilitySuccess(task);
          })
          .catch(() => {
            this.handleSyncFacilityFailure();
          });
      },
      handlePeerSync(peerData) {
        this.closeModal();
        this.startPeerSyncTask({
          facility: this.facilityId,
          device_id: peerData.id,
        })
          .then(task => {
            this.handleSyncFacilitySuccess(task);
          })
          .catch(() => {
            this.handleSyncFacilityFailure();
          });
      },
      closeMenu({ focusMoreOptionsButton = true } = {}) {
        this.isMenuOpen = false;
        if (!focusMoreOptionsButton) {
          return;
        }
        this.$nextTick(() => {
          this.$refs.moreOptionsButton.$el.focus();
        });
      },
      toggleMenu() {
        this.isMenuOpen = !this.isMenuOpen;
        if (!this.isMenuOpen) {
          return;
        }
        this.$nextTick(() => {
          this.$refs.menu.$el.focus();
        });
      },
      findFirstEl() {
        this.$nextTick(() => {
          this.$refs.menu.focusFirstEl();
        });
      },
    },
    $trs: {
      syncData: {
        message: 'Sync facility data',
        context:
          'Option to sync the current facility data with the Learning Equality Kolibri Data Portal in the cloud.',
      },
      learnMore: {
        message: 'Usage and privacy',
        context:
          "A link to 'Usage and privacy' information which pops up in a window when clicked.",
      },
      facility: {
        message: 'Facility',
        context: "Refers to the facility on the 'Sync Facility Data' window.",
      },
      register: {
        message: 'Register',
        context: 'Describes the button to register a new facility.',
      },
      sync: {
        message: 'Sync',
        context:
          "Describes the 'sync' button which is used to synchronize data from a facility with the project on the Kolibri Data Portal.",
      },
    },
  };

</script>


<style lang="scss" scoped>

  /* derived from .core-table-button-col */
  .button-col {
    text-align: right;
  }

  .name {
    display: inline-block;
    margin-right: 8px;
  }

  .loader {
    top: 3px;
    display: inline-block;
    margin-right: 8px;
  }

  /deep/ .button-group-item {
    height: max-content;
    margin-bottom: 8px;
  }

  .menu-option {
    text-align: left;
    cursor: pointer;
  }

</style>
