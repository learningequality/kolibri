import { createLocalVue, mount } from '@vue/test-utils';
import { render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import flushPromises from 'flush-promises';
import VueRouter from 'vue-router';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import { PageNames } from '../../constants';
/* eslint-disable import-x/named */
import useContentLink, { useContentLinkMock } from '../../composables/useContentLink';
import useDeviceSettings, { useDeviceSettingsMock } from '../../composables/useDeviceSettings';
/* eslint-enable import-x/named */

import CompletionModal, { logging } from '../CompletionModal';

jest.mock('../../composables/useContentLink');
jest.mock('../../composables/useDeviceSettings');
jest.mock('../../composables/useLearnerResources');
jest.mock('../../composables/currentDeviceData');
jest.mock('kolibri/composables/useUser');
jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow', () => ({
  __esModule: true,
  default: () => ({ windowBreakpoint: 2, windowHeight: 768, windowWidth: 1024 }),
}));
jest.mock('kolibri-common/apiResources/ContentNodeResource');

const localVue = createLocalVue();
localVue.use(VueRouter);

function getCloseButton(wrapper) {
  return wrapper.findComponent({ ref: 'closeButton' });
}

function getStayHereButton(wrapper) {
  return wrapper.findComponent({ ref: 'staySection' }).findComponent({ ref: 'button' });
}

function getMoveOnButton(wrapper) {
  return wrapper.findComponent({ ref: 'nextContentNodeSection' }).findComponent({ ref: 'button' });
}

function makeWrapper({ propsData, data } = {}) {
  const router = new VueRouter();
  router.push('/');

  return mount(CompletionModal, {
    localVue,
    router,
    propsData: {
      contentNode: {
        id: 'test-content-node',
        ancestors: [],
        parent: 'test-parent',
      },
      isUserLoggedIn: false,
      ...propsData,
    },
    data,
  });
}

describe('CompletionModal', () => {
  it('smoke test', () => {
    const wrapper = makeWrapper();

    expect(wrapper.exists()).toBe(true);
  });

  it('displays close button', () => {
    const wrapper = makeWrapper();

    expect(getCloseButton(wrapper).exists()).toBe(true);
  });

  it('emits `close` event on close button click', () => {
    const wrapper = makeWrapper();
    getCloseButton(wrapper).trigger('click');

    expect(wrapper.emitted().close).toBeTruthy();
    expect(wrapper.emitted().close.length).toBe(1);
  });

  describe('when a user is not logged in', () => {
    let wrapper;

    beforeEach(() => {
      wrapper = makeWrapper({
        propsData: {
          isUserLoggedIn: false,
        },
      });
    });

    it('displays a warning message', () => {
      expect(wrapper.text()).toContain('Sign in or create an account to begin earning points');
    });

    it("doesn't display obtained points", () => {
      expect(wrapper.text()).not.toContain('+ 500 points');
    });
  });

  describe('when a user is logged in', () => {
    let wrapper;

    beforeEach(() => {
      wrapper = makeWrapper({
        propsData: {
          isUserLoggedIn: true,
        },
      });
    });

    it("doesn't display a warning message", () => {
      expect(wrapper.text()).not.toContain('Sign in or create an account to begin earning points');
    });

    it('displays obtained points', () => {
      expect(wrapper.text()).toContain('+ 500 points');
    });

    it('does not display obtained points if wasComplete is true', () => {
      wrapper = makeWrapper({
        propsData: {
          isUserLoggedIn: true,
          wasComplete: true,
        },
      });
      expect(wrapper.text()).not.toContain('+ 500 points');
    });

    it("displays 'Stay and practice' section with 'Stay here' button", async () => {
      const wrapper = makeWrapper();
      await wrapper.setProps({ isUserLoggedIn: true });
      await wrapper.vm.$nextTick();

      expect(wrapper.text()).toContain('Stay and practice');
      expect(getStayHereButton(wrapper).exists()).toBe(true);
    });

    it("emits `close` even on 'Stay here' button click", async () => {
      const wrapper = makeWrapper();
      await wrapper.setProps({ isUserLoggedIn: true });
      await wrapper.vm.$nextTick();
      getStayHereButton(wrapper).trigger('click');

      expect(wrapper.emitted().close).toBeTruthy();
      expect(wrapper.emitted().close.length).toBe(1);
    });
  });

  describe("when a resource doesn't have a next resource", () => {
    let wrapper;

    beforeEach(() => {
      wrapper = makeWrapper();
    });

    it("doesn't display 'Keep going' section", () => {
      expect(wrapper.text()).not.toContain('Keep going');
    });
  });

  describe('when a resource has a next resource', () => {
    let wrapper;

    beforeEach(() => {
      wrapper = makeWrapper({
        data() {
          return { nextContentNode: { title: 'Next content node', id: 'testetesttestst' } };
        },
      });
    });

    it("displays 'Keep going section' with the next resource information and 'Move on' button", () => {
      expect(wrapper.text()).toContain('Keep going');
      expect(wrapper.text()).toContain('Next content node');
      expect(getMoveOnButton(wrapper).exists()).toBe(true);
    });
  });

  describe("when a resource doesn't have any recommended resources", () => {
    let wrapper;

    beforeEach(() => {
      wrapper = makeWrapper({
        propsData: {
          recommendedContentNodes: undefined,
        },
      });
    });

    it("doesn't display 'You may find helpful' section", () => {
      expect(wrapper.text()).not.toContain('You may find helpful');
    });
  });

  describe('when a resource has some recommended resources', () => {
    let wrapper;

    beforeEach(() => {
      wrapper = makeWrapper({
        data() {
          return {
            recommendedContentNodes: [
              { id: 'recommended-resource-1', title: 'The first recommended resource' },
              { id: 'recommended-resource-2', title: 'The second recommended resource ' },
            ],
          };
        },
      });
    });

    it("displays 'You may find helpful' section", () => {
      expect(wrapper.text()).toContain('You may find helpful');
    });

    it('displays all recommended resources as links', () => {
      const recommendedResources = wrapper.findAll("[data-testid='recommended-resource']");

      expect(recommendedResources.length).toBe(2);
      expect(recommendedResources.at(0).text()).toContain('The first recommended resource');
      expect(recommendedResources.at(0).element.tagName).toBe('A');
      expect(recommendedResources.at(1).text()).toContain('The second recommended resource');
      expect(recommendedResources.at(1).element.tagName).toBe('A');
    });
  });

  describe('next resource in the folder', () => {
    const modalStrings = crossComponentTranslator(CompletionModal);
    const contentNode = {
      id: 'current',
      parent: 'folder',
      ancestors: [{ id: 'root' }, { id: 'folder' }],
    };

    function leaf(id) {
      return { id, title: id, is_leaf: true, learning_activities: [] };
    }

    function folder(id, results, more = null) {
      return { id, title: id, is_leaf: false, children: { results, more } };
    }

    function mockTrees(trees) {
      ContentNodeResource.fetchTree.mockImplementation(({ id, params }) =>
        Promise.resolve(trees[params.next__gt ? `${id} ${params.next__gt}` : id]),
      );
    }

    async function renderModal() {
      const router = new VueRouter({
        routes: [{ path: '/c/:id', name: PageNames.TOPICS_CONTENT }],
      });
      await router
        .replace({
          name: PageNames.TOPICS_CONTENT,
          params: { id: 'current' },
          query: { base_languages: 'es' },
        })
        .catch(() => {});
      const view = render(CompletionModal, {
        router,
        props: { contentNode, isUserLoggedIn: true },
      });
      await flushPromises();
      return { router, ...view };
    }

    function moveOnLink() {
      return screen.queryByRole('link', { name: modalStrings.$tr('moveOnButtonLabel') });
    }

    function stayButton() {
      return screen.queryByRole('button', { name: modalStrings.$tr('stayButtonLabel') });
    }

    beforeEach(() => {
      useDeviceSettings.mockImplementation(() =>
        useDeviceSettingsMock({ canAccessUnassignedContent: true }),
      );
      useContentLink.mockImplementation(() =>
        useContentLinkMock({
          genContentLinkKeepCurrentBackLink: id => ({
            name: PageNames.TOPICS_CONTENT,
            params: { id },
          }),
        }),
      );
      ContentNodeResource.fetchRecommendationsFor.mockResolvedValue([]);
      ContentNodeResource.fetchTree.mockReset();
    });

    afterEach(() => {
      useDeviceSettings.mockImplementation(() => useDeviceSettingsMock());
      useContentLink.mockImplementation(() => useContentLinkMock());
      ContentNodeResource.fetchTree.mockReset();
    });

    it('moves on to the next resource of the tree in the language of the route', async () => {
      ContentNodeResource.fetchTree.mockResolvedValue(
        folder('root', [folder('folder', [leaf('first'), leaf('current'), leaf('next')])]),
      );
      await renderModal();
      expect(ContentNodeResource.fetchTree).toHaveBeenCalledWith({
        id: 'root',
        params: expect.objectContaining({ base_languages: 'es' }),
      });
      expect(moveOnLink()).toHaveAttribute('href', '#/c/next');
    });

    it.each([
      [
        'the resource is missing from its folder',
        () => Promise.resolve(folder('root', [folder('folder', [leaf('first')])])),
      ],
      [
        'its folder is missing from the tree',
        () => Promise.resolve(folder('root', [folder('other', [leaf('first')])])),
      ],
      [
        'the tree is not found',
        () => Promise.reject(Object.assign(new Error('404'), { response: { status: 404 } })),
      ],
    ])('offers only to stay when %s', async (_, fetchTree) => {
      ContentNodeResource.fetchTree.mockImplementation(fetchTree);
      await renderModal();
      expect(stayButton()).toBeInTheDocument();
      expect(moveOnLink()).not.toBeInTheDocument();
    });

    it.each([
      [
        'its folder',
        {
          root: folder('root', [folder('other', [])], { id: 'root', params: { next__gt: 1 } }),
          'root 1': folder('root', [folder('folder', [leaf('current'), leaf('next')])]),
        },
      ],
      [
        'the resource',
        {
          root: folder('root', [
            folder('folder', [leaf('first')], { id: 'folder', params: { next__gt: 1 } }),
          ]),
          'folder 1': folder('folder', [leaf('current'), leaf('next')]),
        },
      ],
      [
        'the next resource',
        {
          root: folder('root', [
            folder('folder', [leaf('current')], { id: 'folder', params: { next__gt: 1 } }),
          ]),
          'folder 1': folder('folder', [leaf('next')]),
        },
      ],
    ])('moves on to the next resource when %s is on a later page', async (_, trees) => {
      mockTrees(trees);
      await renderModal();
      expect(moveOnLink()).toHaveAttribute('href', '#/c/next');
    });

    it('focuses the link to the next resource, which Enter follows', async () => {
      ContentNodeResource.fetchTree.mockResolvedValue(
        folder('root', [folder('folder', [leaf('current'), leaf('next')])]),
      );
      const { router } = await renderModal();
      expect(moveOnLink()).toHaveFocus();
      await userEvent.keyboard('{Enter}');
      expect(router.currentRoute.params.id).toBe('next');
    });

    it('focuses the button to stay, which Enter presses, with no next resource', async () => {
      ContentNodeResource.fetchTree.mockResolvedValue(
        folder('root', [folder('folder', [leaf('current')])]),
      );
      const { emitted } = await renderModal();
      expect(stayButton()).toHaveFocus();
      await userEvent.keyboard('{Enter}');
      expect(emitted().close).toHaveLength(1);
    });

    it('offers to stay, and logs the error, when the tree request fails', async () => {
      const logError = jest.spyOn(logging, 'error').mockImplementation(() => {});
      const error = new Error('Network error');
      ContentNodeResource.fetchTree.mockRejectedValue(error);
      await renderModal();
      expect(stayButton()).toBeInTheDocument();
      expect(logError).toHaveBeenCalledWith(expect.any(String), error);
      logError.mockRestore();
    });
  });
});
