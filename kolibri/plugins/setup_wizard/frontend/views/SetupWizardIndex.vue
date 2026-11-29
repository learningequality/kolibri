<template>

  <div class="onboarding">
    <ErrorPage
      v-if="error"
      class="body"
      :class="!windowIsLarge ? 'mobile' : ''"
    />

    <LoadingPage
      v-else-if="loading"
      class="body"
      :class="!windowIsLarge ? 'mobile' : ''"
    />

    <template v-else>
      <router-view />
    </template>
  </div>

</template>


<script>

  import { interpret } from 'xstate';
  import { mapState } from 'vuex';
  import pluginData from 'kolibri-plugin-data';
  import commonCoreStrings from 'kolibri/uiText/commonCoreStrings';
  import useUser from 'kolibri/composables/useUser';
  import usePageTitle from 'kolibri/composables/usePageTitle';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import Lockr from 'lockr';
  import { wizardMachine } from '../machines/wizardMachine';
  import LoadingPage from './submission-states/LoadingPage';
  import ErrorPage from './submission-states/ErrorPage';
  import { pageTitleStrings } from './pageTitleStrings';

  function getStateRoute(state) {
    return Object.values(state?.meta || {})[0]?.route;
  }

  export default {
    name: 'SetupWizardIndex',
    components: {
      LoadingPage,
      ErrorPage,
    },
    mixins: [commonCoreStrings],
    setup() {
      usePageTitle(pageTitleStrings.setupWizardPageTitle$, {
        hasVisibleHeading: true,
        hasOwnErrorPage: true,
      });
      const { windowIsLarge } = useKResponsiveWindow();
      const { isAppContext } = useUser();
      return { isAppContext, windowIsLarge };
    },
    data() {
      return {
        service: interpret(wizardMachine),
      };
    },
    provide() {
      return {
        wizardService: this.service,
      };
    },
    computed: {
      ...mapState(['loading', 'error']),
    },
    created() {
      /*
       * The interpreted wizardMachine is an object that lets you move between states.
       * It's current state value has no side effects or dependencies - so we can store it
       * as data - then when we initialize the machine each time, we can pass it that data
       * to resume the machine as we had saved it.
       *
       * A key part of this is that we synchronize our router with the machine on every
       * transition as each state entry has a `meta` property with a route name that maps
       * to a route definition which maps to a specific component.
       *
       * So - when we load the initial state, the user resumes where they left off if they
       * are on the same browser (although we could persist it to the backend if needed too).
       *
       * NOTE: There may be times when we want to reset to the beginning, unsetting the value
       * using Lockr and redirecting to '/' should do the trick.
       */

      const synchronizeRouteAndMachine = state => {
        if (!state) return;

        const route = getStateRoute(state);
        if (route ? this.$route.name !== route.name : this.$route.path !== '/') {
          this.$router.replace(route || '/');
        }
      };

      const persistedState = Lockr.get('savedState');
      const savedState =
        persistedState &&
        persistedState !== 'initializeContext' &&
        wizardMachine.resolveState(persistedState);
      if (getStateRoute(savedState)) {
        synchronizeRouteAndMachine(savedState);
        this.service.start(savedState);
      } else {
        this.service.send({
          type: 'CONTINUE',
          value: this.isAppContext && pluginData.canGetOSUser,
        });
        this.service.start();
      }

      this.removeRouteGuard = this.$router.beforeEach((to, from, next) => {
        const route = getStateRoute(this.service.getSnapshot());
        if (route && to.name !== route.name) {
          next({ ...route, replace: true });
        } else {
          next();
        }
      });

      this.service.onTransition(state => {
        synchronizeRouteAndMachine(state);
        Lockr.set('savedState', this.service._state);
      });
    },
    destroyed() {
      if (this.removeRouteGuard) {
        this.removeRouteGuard();
      }
      Lockr.set('savedState', null);
      this.service.stop();
    },
  };

</script>


<style lang="scss" scoped>

  @import '~kolibri-design-system/lib/styles/definitions';

  // from http://nicolasgallagher.com/micro-clearfix-hack/
  @mixin clearfix() {
    zoom: 1;

    &::after,
    &::before {
      display: table;
      content: '';
    }

    &::after {
      clear: both;
    }
  }

  .onboarding {
    @include clearfix(); // child margin leaks up into otherwise empty parent

    width: 100%;
  }

  .body {
    width: 90%;
    max-width: 550px;
    margin-top: 64px;
    margin-right: auto;
    margin-bottom: 32px;
    margin-left: auto;
  }

  .page-wrapper {
    padding: 8px;
  }

  // Override KPageContainer styles
  /deep/ .page-container {
    overflow: visible;

    &.small {
      padding: 16px;
    }
  }

  /deep/ .mobile {
    margin-top: 40px;
    margin-bottom: 24px;
  }

</style>
