<template>

  <!--
    Custom on-screen numeric keypad.

    Perseus ships its own math-input keypad, but it hard-codes ASCII digits and
    its own layout/styling, so it can't render the content's native numeral
    system and never sat well inside Kolibri. We render our own keypad instead
    (wired to Perseus via the KeypadContext bridge in useKeypad) so we control
    both the i18n of the digits and the presentation.
  -->
  <div
    ref="root"
    :style="spacerStyle"
  >
    <div
      ref="anchor"
      class="keypad-anchor"
      :style="anchorStyle"
    >
      <transition name="keypad-slide">
        <div
          v-show="active"
          ref="container"
          class="numeric-keypad"
        >
          <div
            class="keypad-body"
            :style="keypadBodyStyle"
            @keydown.enter.stop
          >
            <div
              class="keypad-grid"
              :class="{ 'expression-grid': isExpression }"
            >
              <!--
                The item's rows first in DOM for tab order, then numbers, then
                operators. Each key carries its own grid placement in
                key.gridStyle (see keys.js).

                @mousedown.native.prevent stops the button from stealing focus
                from the math input on press. Without it the input blurs, which
                dismisses the keypad and drops the cursor, so the key press would
                never land in the field.
              -->
              <KButton
                v-for="key in keysInTabOrder"
                :key="key.id"
                :text="key.label"
                :aria-label="key.ariaLabel()"
                class="key-btn"
                :class="{ secondary: key.secondary }"
                :style="key.gridStyle"
                :primary="false"
                appearance="flat-button"
                :appearanceOverrides="
                  key.itemRow && key.label.length > 1 ? wordKeyStyles : keyStyles
                "
                @click="onPress(key.id)"
                @mousedown.native.prevent
              />
            </div>
            <div
              class="nav-pad"
              :class="{ 'nav-pad-horizontal': !showVerticalNav }"
            >
              <KIconButton
                v-if="showVerticalNav"
                icon="chevronUp"
                :ariaLabel="upArrow$()"
                appearance="raised-button"
                size="small"
                class="nav-btn nav-up"
                @click="onPress('UP')"
                @mousedown.native.prevent
              />
              <KIconButton
                :icon="isRtl ? 'chevronRight' : 'chevronLeft'"
                :ariaLabel="leftArrow$()"
                appearance="raised-button"
                size="small"
                class="nav-btn nav-left"
                @click="onPress('LEFT')"
                @mousedown.native.prevent
              />
              <div
                v-if="showVerticalNav"
                class="nav-spacer"
              ></div>
              <KIconButton
                :icon="isRtl ? 'chevronLeft' : 'chevronRight'"
                :ariaLabel="rightArrow$()"
                appearance="raised-button"
                size="small"
                class="nav-btn nav-right"
                @click="onPress('RIGHT')"
                @mousedown.native.prevent
              />
              <KIconButton
                v-if="showVerticalNav"
                icon="chevronDown"
                :ariaLabel="downArrow$()"
                appearance="raised-button"
                size="small"
                class="nav-btn nav-down"
                @click="onPress('DOWN')"
                @mousedown.native.prevent
              />
            </div>
            <!--
              size="small" (32x32) rather than "mini": KIconButton forces
              minWidth: 32px, so a 24px "mini" button renders as an oval. "small"
              keeps width and height equal for a true circle.
            -->
            <KIconButton
              icon="close"
              :ariaLabel="closeLabel()"
              appearance="flat-button"
              size="small"
              class="close-btn"
              @click="dismiss"
              @mousedown.native.prevent
            />
          </div>
        </div>
      </transition>
    </div>
  </div>

</template>


<script>

  import { computed, nextTick, ref, watch } from 'vue';
  import { useElementSize, useEventListener } from '@vueuse/core';
  import { themeTokens } from 'kolibri-design-system/lib/styles/theme';
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
  import { injectKeypad } from '../../composables/useKeypad';
  import useScrollContainer from '../../composables/useScrollContainer';
  import translator from '../../strings/numericKeypadStrings';
  import { getLocaleNumberSymbols } from '../../utils/localeNumbers';
  import { fractionLayout, expressionLayout } from './keys';

  const FIELD_MARGIN = 16;
  const SCROLLING_OVERFLOWS = new Set(['auto', 'scroll']);

  export default {
    name: 'NumericKeypad',
    setup(props) {
      const keypad = injectKeypad();
      const root = ref(null);
      const container = ref(null);
      const anchor = ref(null);

      // Keep the API's getDOMNode in sync with the container ref
      watch(container, el => {
        keypad.setDOMNode(el);
      });

      // --- Vertical positioning ---
      //
      // The keypad is a full-width bar pinned to the bottom of the content's
      // scrolling region, just above each host's bottom chrome. Rather than
      // reason about each host's layout, we detect the outermost scrollable
      // ancestor and follow its visible viewport rect (clamped to the window).
      // Outermost (not nearest) because the content nests inner scrollable
      // cards (e.g. KPageContainer) that scroll within the real viewport.
      // A fixed-position bar at `window.innerHeight - rect.bottom` then sits at
      // that region's visible bottom regardless of how tall the content grows.
      const { containerRect, updateRect } = useScrollContainer(anchor, {
        strategy: 'outermost',
      });

      const anchorStyle = computed(() => {
        const rect = containerRect.value;
        return {
          bottom: `${window.innerHeight - rect.bottom}px`,
          left: `${rect.left}px`,
          width: `${rect.width}px`,
        };
      });

      // The scroll container's viewport rect is computed on mount and on
      // resize; recompute when the keypad opens in case the surrounding layout
      // settled after mount (e.g. content finished loading).
      watch(keypad.active, isActive => {
        if (isActive) {
          nextTick(updateRect);
        }
      });

      const { height: keypadHeight } = useElementSize(container, undefined, {
        box: 'border-box',
      });

      const spacerStyle = computed(() => ({ height: `${keypadHeight.value}px` }));

      function revealFocusedField() {
        const field = document.activeElement;
        const host = root.value?.parentElement;
        if (!keypadHeight.value || !host?.contains(field) || container.value.contains(field)) {
          return;
        }
        const keypadTop = containerRect.value.bottom - keypadHeight.value;
        let overlap = field.getBoundingClientRect().bottom + FIELD_MARGIN - keypadTop;
        for (let el = field.parentElement; el && overlap > 0; el = el.parentElement) {
          if (
            el === document.scrollingElement ||
            SCROLLING_OVERFLOWS.has(getComputedStyle(el).overflowY)
          ) {
            const scrollTop = el.scrollTop;
            el.scrollTop += overlap;
            overlap -= el.scrollTop - scrollTop;
          }
        }
      }

      watch(keypadHeight, () => {
        nextTick(revealFocusedField);
      });

      useEventListener(document, 'focusin', () => {
        nextTick(revealFocusedField);
      });

      const symbols = computed(() => getLocaleNumberSymbols(props.lang?.id));

      const isExpression = computed(() => keypad.keypadConfig.value?.keypadType === 'EXPRESSION');

      const useTimes = computed(() => keypad.keypadConfig.value?.times);
      const showVerticalNav = computed(() => keypad.keypadConfig.value?.showVerticalNav !== false);
      const excludeKeys = computed(() => keypad.keypadConfig.value?.excludeKeys || []);

      const fineLine = themeTokens().fineLine;

      // Style overrides for KButton to match keypad sizing
      const keyBtnBaseStyles = {
        minHeight: '48px',
        minWidth: '0',
        fontSize: '18px',
        fontWeight: '700',
        textTransform: 'none',
        padding: '0',
        borderRadius: '4px',
      };

      const keyStyles = {
        ...keyBtnBaseStyles,
        border: `1px solid ${fineLine}`,
        backgroundColor: 'var(--palette-grey-v100)',
      };

      const wordKeyStyles = { ...keyStyles, fontSize: '14px' };

      const { upArrow$, downArrow$, leftArrow$, rightArrow$ } = translator;

      const { closeAction$ } = coreStrings;

      // Drop shadow is applied via the %dropshadow-2dp placeholder in the
      // style block; only the themed colours need to be computed here.
      const keypadBodyStyle = {
        background: 'var(--tokens-surface)',
        border: `1px solid ${fineLine}`,
        borderBottom: 'none',
      };

      const visibleKeys = computed(() => {
        const layout = isExpression.value
          ? expressionLayout(symbols.value, useTimes.value, props.divideLabel, {
            buttonSets: props.buttonSets,
            extraKeys: keypad.keypadConfig.value?.extraKeys || [],
            keyLabels: props.keyLabels,
          })
          : fractionLayout(symbols.value);
        return excludeKeys.value.length
          ? layout.filter(k => !excludeKeys.value.includes(k.id))
          : layout;
      });

      const keysInTabOrder = computed(() => {
        const keys = visibleKeys.value;
        return [
          ...keys.filter(k => k.itemRow),
          ...keys.filter(k => !k.itemRow && !k.secondary),
          ...keys.filter(k => !k.itemRow && k.secondary),
        ];
      });

      function onPress(keyId) {
        if (keyId === 'DISMISS') {
          keypad.dismiss();
          return;
        }
        keypad.handleKeyPress(keyId);
      }

      return {
        root,
        container,
        anchor,
        anchorStyle,
        spacerStyle,
        active: keypad.active,
        dismiss: keypad.dismiss,
        isExpression,
        showVerticalNav,
        keysInTabOrder,
        onPress,
        keyStyles,
        wordKeyStyles,
        upArrow$,
        downArrow$,
        leftArrow$,
        rightArrow$,
        closeLabel: closeAction$,
        keypadBodyStyle,
      };
    },
    props: {
      lang: {
        type: Object,
        default: null,
      },
      // What the host's DIVIDE key inserts, e.g. `:` in Perseus's colon languages
      divideLabel: {
        type: String,
        default: '÷',
      },
      // The `buttonSets` of the host's expression fields, e.g. `trig` for sin, cos and tan
      buttonSets: {
        type: Array,
        default: () => [],
      },
      // `{ label, ariaLabel }` for the function, relation and Greek letter keys, by key id
      keyLabels: {
        type: Object,
        default: () => ({}),
      },
    },
  };

</script>


<style lang="scss" scoped>

  @import '~kolibri-design-system/lib/styles/definitions';

  /*! rtl:begin:ignore */

  // Pinned to the scroll container's visible bottom via inline left/width/bottom
  // (see anchorStyle). Fixed positioning keeps it locked to that viewport region
  // independent of how the content scrolls or grows.
  .keypad-anchor {
    position: fixed;
    z-index: 10;
    overflow: hidden;
    pointer-events: none;
  }

  .numeric-keypad {
    display: flex;
    justify-content: center;
    pointer-events: none;
  }

  .keypad-body {
    @extend %dropshadow-2dp;

    position: relative;
    display: flex;
    gap: 16px;
    width: 100%;
    max-width: 540px;
    padding: 6px;
    pointer-events: auto;
    direction: ltr;
  }

  .close-btn {
    position: absolute;
    top: 4px;
    right: 4px;
  }

  .keypad-grid {
    display: grid;
    flex: 1;
    grid-template-rows: repeat(4, 1fr);
    grid-template-columns: repeat(4, 1fr);
    gap: 4px;
  }

  .keypad-grid.expression-grid {
    grid-template-rows: none;
    grid-template-columns: repeat(6, 1fr);
    grid-auto-rows: 1fr;
  }

  /* Navigation pad: 3×3 cross layout */
  .nav-pad {
    display: grid;
    flex-shrink: 0;
    grid-template-rows: repeat(3, 44px);
    grid-template-columns: repeat(3, 44px);
    gap: 0;
    align-self: center;
  }

  // LEFT/RIGHT, side by side, instead of the 3x3 cross.
  .nav-pad-horizontal {
    grid-template-rows: 44px;
    grid-template-columns: repeat(2, 44px);
    gap: 8px;
  }

  .nav-spacer {
    grid-row: 2;
    grid-column: 2;
  }

  .nav-up {
    grid-row: 1;
    grid-column: 2;
  }

  .nav-left {
    grid-row: 2;
    grid-column: 1;
  }

  .nav-right {
    grid-row: 2;
    grid-column: 3;
  }

  .nav-down {
    grid-row: 3;
    grid-column: 2;
  }

  .nav-pad-horizontal .nav-left {
    grid-row: 1;
    grid-column: 1;
  }

  .nav-pad-horizontal .nav-right {
    grid-row: 1;
    grid-column: 2;
  }

  /* Slide transition */
  .keypad-slide-enter-active,
  .keypad-slide-leave-active {
    transition: transform 0.2s ease-out;
  }

  .keypad-slide-enter,
  .keypad-slide-leave-to {
    transform: translate3d(0, 100%, 0);
  }

  /*! rtl:end:ignore */

</style>
