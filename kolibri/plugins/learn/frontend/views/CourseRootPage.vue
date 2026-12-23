<template>

  <router-view :key="$route.params.courseId || $route.params.courseSessionId" />

</template>


<script>

  import usePreviousRoute from 'kolibri-common/composables/usePreviousRoute';

  export default {
    name: 'CourseRootPage',
    setup() {
      usePreviousRoute();
    },
  };

</script>
