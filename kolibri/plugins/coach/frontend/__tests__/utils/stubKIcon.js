import Vue from 'vue';

// Stub only the design system's leaf KIcon (registered globally by KThemePlugin), so
// LearningActivityIcon's own array-vs-single-activity icon logic still runs for real -
// a test that mocked LearningActivityIcon itself would still pass if that logic broke.
Vue.component('KIcon', {
  props: { icon: { type: String, required: true } },
  render(h) {
    return h('span', { attrs: { 'data-icon': this.icon } });
  },
});

export function iconsIn(element) {
  return [...element.querySelectorAll('[data-icon]')].map(el => el.dataset.icon);
}
