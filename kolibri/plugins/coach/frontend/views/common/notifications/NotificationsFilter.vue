<template>

  <div>
    <KSelect
      :label="$tr('resourceTypeLabel')"
      :options="resourceTypeOptions"
      :inline="true"
      :value="resourceType"
      @change="$emit('update:resourceFilter', $event.value)"
    />
    <KSelect
      :label="$tr('progressTypeLabel')"
      :options="progressTypeOptions"
      :inline="true"
      :value="progressType"
      @change="$emit('update:progressFilter', $event.value)"
    />
  </div>

</template>


<script>

  import { ContentNodeKinds, LearningActivities } from 'kolibri/constants';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import useLearningActivities from 'kolibri-common/composables/useLearningActivities';
  import {
    NotificationEvents,
    NotificationObjects,
  } from '../../../constants/notificationsConstants';
  import commonCoach from '../../common';

  const ACTIVITY_OPTIONS = [
    LearningActivities.WATCH,
    LearningActivities.READ,
    LearningActivities.PRACTICE,
    LearningActivities.REFLECT,
    LearningActivities.LISTEN,
    LearningActivities.CREATE,
    LearningActivities.EXPLORE,
  ];

  export default {
    name: 'NotificationsFilter',
    mixins: [commonCoach, commonCoreStrings],
    setup() {
      const { getLearningActivityLabel } = useLearningActivities();
      return { getLearningActivityLabel };
    },
    props: {
      enabledFilters: {
        type: Object,
        required: true,
      },
    },
    data() {
      return {
        progressType: null,
        resourceType: null,
      };
    },
    computed: {
      progressTypeOptions() {
        return [
          {
            label: this.coreString('allLabel'),
            value: 'all',
          },
          {
            label: this.coachString('helpNeededLabel'),
            value: NotificationEvents.HELP_NEEDED,
            disabled: this.progressIsDisabled(NotificationEvents.HELP_NEEDED),
          },
          {
            label: this.coachString('startedLabel'),
            value: NotificationEvents.STARTED,
            disabled: this.progressIsDisabled(NotificationEvents.STARTED),
          },
          {
            label: this.coreString('completedLabel'),
            value: NotificationEvents.COMPLETED,
            disabled: this.progressIsDisabled(NotificationEvents.COMPLETED),
          },
        ];
      },
      resourceTypeOptions() {
        return [
          {
            label: this.coreString('allLabel'),
            value: 'all',
          },
          {
            label: this.coreString('lessonsLabel'),
            value: ContentNodeKinds.LESSON,
            disabled: this.resourceIsDisabled(NotificationObjects.LESSON),
          },
          {
            label: this.coreString('quizzesLabel'),
            value: 'quiz',
            disabled: this.resourceIsDisabled(NotificationObjects.QUIZ),
          },
          ...ACTIVITY_OPTIONS.map(activity => ({
            label: this.getLearningActivityLabel(activity),
            value: activity,
            disabled: this.resourceIsDisabled(activity),
          })),
        ];
      },
    },
    beforeMount() {
      this.progressType = this.progressTypeOptions[0];
      this.resourceType = this.resourceTypeOptions[0];
    },
    methods: {
      resourceIsDisabled(value) {
        return !this.enabledFilters.resource.includes(value);
      },
      progressIsDisabled(value) {
        return !this.enabledFilters.progress.includes(value);
      },
    },
    $trs: {
      progressTypeLabel: {
        message: 'Progress type',
        context: 'Filter where coach can check learner progress based on different statuses.',
      },
      resourceTypeLabel: {
        message: 'Resource type',
        context:
          'Coaches can filter learner activity by the type of resources they are working on.',
      },
    },
  };

</script>


<style lang="scss" scoped></style>
