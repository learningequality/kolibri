<template>

  <Backdrop
    :transitions="true"
    class="backdrop"
  >
    <div
      class="viewer"
      :class="{ 'viewer-small': windowIsSmall, 'viewer-medium': windowBreakpoint <= 3 }"
    >
      <nav>
        <KToolbar
          ref="toolbar"
          class="toolbar"
          :showIcon="true"
        >
          <template #icon>
            <KIconButton
              icon="close"
              :color="$themeTokens.textInverted"
              @click="$emit('close')"
            />
          </template>

          <span dir="auto">
            {{ contentNode.title }}
          </span>
        </KToolbar>
      </nav>

      <main>
        <ContentItem
          :key="contentNode.id"
          :contentNode="contentNode"
        />
      </main>
    </div>
  </Backdrop>

</template>


<script>

  import KToolbar from 'kolibri-design-system/lib/KToolbar';
  import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
  import Backdrop from 'kolibri/components/Backdrop';
  import ContentItem from './ContentItem';

  export default {
    name: 'ContentModal',
    components: {
      Backdrop,
      ContentItem,
      KToolbar,
    },
    setup() {
      const { windowIsSmall, windowBreakpoint } = useKResponsiveWindow();
      return { windowIsSmall, windowBreakpoint };
    },
    props: {
      contentNode: {
        type: Object,
        required: true,
      },
    },
  };

</script>


<style lang="scss" scoped>

  .backdrop {
    z-index: 4;
  }

  .viewer {
    z-index: inherit;
    width: 80%;
    max-height: calc(100vh - 80px);
    margin: 40px auto;
    overflow: hidden;
    background-color: var(--tokens-surface);
    border-radius: 4px;
  }

  .viewer-medium {
    width: 90%;
  }

  .viewer-small {
    width: 100%;
    height: 100vh;
    max-height: 100vh;
    margin: 0;
    border-radius: 0;
  }

  .toolbar {
    color: var(--tokens-textInverted);
    background-color: var(--tokens-primary);
  }

</style>
