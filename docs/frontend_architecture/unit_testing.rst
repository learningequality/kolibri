Unit testing
============

Frontend unit testing is carried out using `Jest <https://facebook.github.io/jest/>`__. **We strongly encourage comprehensive testing** of all frontend code.

.. note::
  For general testing principles including Test-Driven Development (TDD), see :ref:`tdd`.
  For backend (Python) testing, see :doc:`/backend_architecture/testing`.

Testing Library
---------------

**Use Vue Testing Library for all new tests.** Vue Test Utils is legacy and being phased out.

- **New tests:** Use `Vue Testing Library <https://testing-library.com/docs/vue-testing-library/intro/>`__
- **Existing tests:** vue-test-utils tests remain but should not be extended

What Should Be Tested
----------------------

Nearly all frontend code is amenable to testing. You should write tests for:

- Component behavior and user interactions
- State management (composables, computed properties)
- API calls and data transformations
- Business logic and utility functions

**Avoid testing:**

- Purely declarative Vue templates (just the rendering result without logic)
- Third-party library internals

Test File Organization
----------------------

Test files are located in ``__tests__/`` directories following Jest conventions:

.. code-block:: text

  components/
  ├── __tests__/
  │   ├── MyComponent.spec.js
  │   └── AnotherComponent.spec.js
  ├── MyComponent.vue
  └── AnotherComponent.vue

Basic Examples
--------------

All the tests are written in JavaScript. An example test is shown below:

.. code-block:: javascript

  // Testing a JavaScript module
  var assert = require('assert');

  var SearchModel = require('../src/search/search_model.js');

  describe('SearchModel', function() {
    describe('default result', function() {
      it('should be empty an empty array', function () {
        var test_model = new SearchModel();
        assert.deepEqual(test_model.get("result"), []);
      });
    });
  });

  // Testing a UI component
  import { render, screen } from '@testing-library/vue';
  import Heading from './Heading.vue';

  describe('Heading', () => {
    it('renders a heading', async () => {
      render(Heading, {
        props: {
          text: 'Hello, world!',
        },
      });

      expect(screen.getByRole('heading')).toHaveTextContent('Hello, world!');
    });
  });


Vue Testing Library (VTL) is our standard for testing Vue components. It allows us to test UI components in a user-centric way.

VTL is based on the philosophy that "The more your tests resemble the way your software is used, the more confidence they can give you." Rather than dealing with instances of rendered Vue components, it works with actual DOM nodes and simulates interactions the same way users would.

**Note:** Older tests may use vue-test-utils, but all new tests should use Vue Testing Library.

To learn more about VTL, you can check its `examples page <https://testing-library.com/docs/vue-testing-library/examples>`__. You can also check out our `testing templates <testing_layout.html>`__ and our style guide to start writing new test suites in Kolibri.

Style Guide
-----------

Here are some of the conventions that we prefer to follow while testing so that uniformity is maintained across the codebase:

Naming Conventions
~~~~~~~~~~~~~~~~~~

Each folder is expected to have a ``__tests__`` folder, which would contain all the test files for the files in the same (whether ``.js`` or ``.vue``). The test files are expected to follow the naming convention ``<Name of the file being tested>.spec.js``.

Use of ``renderComponent`` function
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

To avoid repeating boilerplate code while testing Vue components, define a ``renderComponent`` function to set up all the necessary mocks and default props values to render the component to test. It can also revieve an optional argument ``props``, which can be used to overwrite:

-  The default props passed to the component being rendered
-  Configuration passed to other mocks (like the values the getters for store mock should return, arguments to Vue Router etc.) according to the test case. This is especially useful when you have a lot of tests that need to render the same component with the same configuration. Here is an example of how you can define a ``renderComponent`` function:

.. code:: javascript

   // Helper function to render the component with Vuex store
   const renderComponent = props => {
     const { store = {}, ...componentProps } = props;

     return render(TotalPoints, {
       store: {
         getters: {
           totalPoints: () => store.totalPoints ?? 0,
           currentUserId: () => store.currentUserId ?? "user-01",
         },
       },
       props: componentProps,
     });
   };

   ...

    // Usage in the test
    it('renders the total points', async () => {
      renderComponent({
        store: { totalPoints: 10 }
        isActive: true,
        showPoints: true,
      });

      expect(screen.getByTestId('total-points')).toHaveTextContent('10');
    });

In this example, the ``renderComponent`` function is used to render the ``TotalPoints`` component. All the keys in the ``props`` object are passed as props to the component, and the ``store`` object is used to mock the Vuex store. To see more such mocking examples, you can check out the `testing layout documentation <testing_layout.html>`__.

Add smoke tests
~~~~~~~~~~~~~~~

Add a smoke test to every test suites that only renders the most basic example of a component, where the only thing about assert is that the simplest render does not throw an error. This is useful to ensure that the component is not broken due to some basic error like a missing import or a syntax error.

Use describe blocks
~~~~~~~~~~~~~~~~~~~

Use ``describe`` blocks to group unit tests that test similar functionality. Nest describe blocks to group tests that are more closely related. This helps in organizing the tests and makes it easier to understand the test suite, specially in the case of larger components.

Avoid long and complex unit tests
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A unit test should be kept simple and test a single execution flow, so that it is easy for someone else to read the test and understand the functionality of the component. You can always group related execution flows together using a ``describe`` block so that the test suite is organized.

Reference translation keys, not hardcoded strings
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When querying the DOM in tests, never use hardcoded strings or regex patterns to match translated text. Such strings duplicate the translation and are hard to maintain. Instead, reference the translation keys directly. This way, if the translation changes, the test will still be valid and will not require updates.

.. code-block:: javascript

  // ❌
  getByRole('button', { name: /toggle/i });
  findAllByText('This field is required')
  getByText('You have reached the learner limit');

  // ✅
  // core strings
  import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
  const { deleteAction$ } = coreStrings;

  getByRole('button', { name: deleteAction$() });

  // feature strings
  import { coursesStrings } from 'kolibri-common/strings/coursesStrings';
  const { noTestDataLabel$, sparklineDistributionLabel$ } = coursesStrings;

  expect(getByTestId('empty-state')).toHaveTextContent(noTestDataLabel$());
  expect(getByTestId('sparkline-summary')).toHaveTextContent(
    sparklineDistributionLabel$({ lowCount: 1, midCount: 0, highCount: 4 }),
  );

  // when strings defined as in-component `$trs` (obsolete pattern),
  // have to use `createTranslator` in the test
  import { createTranslator } from 'kolibri/utils/i18n';
  import TimeDuration from 'kolibri-common/components/TimeDuration';

  const { minutes$ } = createTranslator(TimeDuration.name, TimeDuration.$trs);

  expect(getByTestId('time-spent')).toHaveTextContent(minutes$({ value: 2 }));

For strings that appear in the test itself (e.g. test data), assign the value to a named constant and reference it in both the setup and the assertion. This makes the relationship between input and expected output explicit and avoids the risk of typos or mismatches between the two.

.. code-block:: javascript

  // ❌
  renderTopBar({ title: 'Test book title' });
  expect(screen.getByRole('heading', { name: 'Test book title' })).toBeInTheDocument();

  // ✅
  const BOOK_TITLE = 'Test book title';
  renderTopBar({ title: BOOK_TITLE });
  expect(screen.getByRole('heading', { name: BOOK_TITLE })).toBeInTheDocument();

The only exceptions are hardcoded strings used as ``data-testid`` values for ``*ByTestId`` queries, and standalone characters that are not typically translated, such as dashes, digits, or percentages:

.. code-block:: javascript

  // ✅
  screen.getByTestId('summary-table');

  // KTable cells are 'gridcell', not 'cell'
  screen.getAllByRole('gridcell', { name: '—' });
  screen.getByRole('gridcell', { name: '52' });
  await screen.findByRole('gridcell', { name: '90%' });

Avoid using stubs
~~~~~~~~~~~~~~~~~

Except in very rare cases where stubbing is absolutely unavoidable (e.g. content renderers), avoid using stubs. Stubs replace real child components with simplified stand-ins, which means the test no longer exercises real rendering, slot wiring, event propagation, or accessibility attributes. Tests that rely on stubs can pass while hiding bugs that only surface in production, and their frequent use undermines the purpose of Testing Library: tests should interact with the UI the way a real user would, and stubs make that impossible by removing the very elements users interact with.

.. code-block:: javascript

  // ❌
  render(LearningObjectivesReport, {
    stubs: {
      KTable: { template: '<div />' },
    },
  });

  // ✅
  render(LearningObjectivesReport);

Use default props
~~~~~~~~~~~~~~~~~

Use default props that are not relevant to your unit test: within your ``renderComponent`` functions declare default props so that you do not have to define them in unit tests where they are not relevant.

For example, if a component has two props, ``dataList`` and ``isActive``, if might be a good idea to define the ``isActive`` prop as a default prop in the ``renderComponent`` function with a default value of ``true``. This way, you can avoid defining the ``isActive`` prop in most of the unit tests testing how the component handles the ``dataList`` prop. For the cases where you want to test the component with ``isActive`` set to ``false``, you can always override the default prop in the unit test.

Explicitly declare props that are relevant to your unit test
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Avoid using default props for inputs that are relevant to your unit tests, and instead declare them explicitly in your test. For example, if we are testing the rendering of a list, then let's explicitly declare the list in the unit test. Let's not wait until someone else reading the test has to go to the ``renderComponent`` function to see what the unit test input was.

Queries
~~~~~~~

VTL provides a number of `queries <https://testing-library.com/docs/vue-testing-library/cheatsheet#queries>`__ that can be used to query the DOM nodes. There are primarily three types of queries: ``get``, ``query`` and ``find``. All of these queries have different variants, which are used to query the DOM nodes based on different criteria. Some examples of the same include: ``getByText``, ``queryByRole``, ``findByText`` etc. These queries also have a recommened priority based on what the user would most likely interact with. You can read more about the same `here <https://testing-library.com/docs/queries/about#priority>`__.

Assert on specific elements, not text presence
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``*ByText`` query matches anywhere in the DOM, so asserting that its match exists passes wherever the text renders: in the wrong element, the wrong state, or a leftover from another branch. These assertions are too weak to fail:

- ``getByText(...)`` with ``toBeInTheDocument()`` or ``toBeVisible()``
- ``getAllByText(...).length > 0``
- a bare ``getByText(...)``, ``getAllByText(...)`` or ``findByText(...)`` used as the assertion
- any of these scoped with ``within()``: the match can still be any element in the region

Instead, find the element by what it is, then assert on it:

- a role query with ``name``
- ``within()`` scoping a role query to the region under test
- ``getByTestId(...)`` with `toHaveTextContent <https://github.com/testing-library/jest-dom#tohavetextcontent>`__ when no role fits

.. code-block:: javascript

  // ❌
  expect(screen.getByText(deleteAction$())).toBeInTheDocument();
  expect(screen.getByText(noTestDataLabel$())).toBeVisible();
  expect(screen.getAllByText(minutes$({ value: 2 })).length).toBeGreaterThan(0);

  // ✅
  expect(screen.getByRole('button', { name: deleteAction$() })).toBeEnabled();
  const dialog = screen.getByRole('dialog', { name: learnerLimitReachedHeading$() });
  expect(within(dialog).getByRole('button', { name: goToFacilitySettingsLabel$() })).toBeVisible();
  expect(screen.getByTestId('empty-state')).toHaveTextContent(noTestDataLabel$());

Negation is the inverse case: the broad query makes it strong.

- ``expect(screen.queryByText(...)).not.toBeInTheDocument()`` fails if the text appears anywhere in the DOM as an element's whole own text.
- ``.not.toBeVisible()`` fails if the text is visible; it also fails on ``null``, so only use it for text that renders hidden.
- A negated check also passes for a string that never renders, such as the wrong translation key, so pair it with a test where the same query matches. That positive test is the one place a ``*ByText`` match may be asserted.
- ``toContainElement`` in the positive test also pins the match inside the expected region:

.. code-block:: javascript

  const queryLimitMessage = () => screen.queryByText(learnerCreationDisabled$());

  it('explains why learner creation is disabled at the learner limit', () => {
    renderComponent({ learnerLimitReached: true });
    expect(screen.getByTestId('learner-limit-message')).toContainElement(queryLimitMessage());
  });

  it('shows no learner limit message below the limit', () => {
    renderComponent({ learnerLimitReached: false });
    expect(queryLimitMessage()).not.toBeInTheDocument();
  });

Making use of VTL ``screen`` object
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

For querying DOM nodes, the preferred way is to use the ``screen`` object provided by ``@testing-library/vue``. So instead of destructuring the queries functions from the object returned by the VTL ``render`` function, you can use the VTL ``screen`` object for faster access to all its queries:

.. code-block:: javascript

  // ❌
  const {getByRole} = render(Example)
  const errorMessage = getByRole('alert')

  // ✅
  render(<Example />)
  const errorMessage = screen.getByRole('alert')

Prefer the ``userEvent`` package over ``fireEvent`` to simulate user interactions
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

`@testing-library/user-event <https://testing-library.com/docs/user-event/intro/>`__ is a package that's built on top of `fireEvent <https://testing-library.com/docs/dom-testing-library/api-events/#fireevent>`__, but it provides several methods that resemble the user interactions more closely. You should use ``userEvent`` to mock the user interactions by default, and only fallback to ``fireEvent`` when you need more granular control.

For example, using ``fireEvent.change`` on an text input will simply trigger a single change event on the input. However using the ``userEvent.type`` function, it will trigger ``keyDown``, ``keyPress``, and ``keyUp`` events for each character as well. It's much closer to the user's actual interactions. This has the benefit of working well with libraries that you may use which don't actually listen for the change event.

Using ``testing-library/jest-dom``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

`testing-library/jest-dom <https://github.com/testing-library/jest-dom>`__ provides a set of custom jest matchers that extend jest to common usecases for frontend testing, like checking classes, attributes text content, CSS properties etc. The use of these matchers helps to make the tests more declarative and clear to read and maintain. Please make sure you use the appropiate matcher from the same, and not just the regular default matchers. The library is already imported as a part of the setup, so you needn't import it your test files. You would also get help from your editor in the same due to the configured `Jest DOM ESLint plugin <https://github.com/testing-library/eslint-plugin-jest-dom>`__!

Here are some examples of the matchers provided by the library, and how they make the tests more readable and declarative:

.. code-block:: javascript

  // ❌
  expect(inputElement).disabled.toBeTruthy()
  expect(sampleElement.classList.contains('active')).toBeTruthy()
  expect(sampleElement.textContent).toBe('Hello, world!')

  // ✅
  expect(inputElement).toBeDisabled()
  expect(sampleElement).toHaveClass('active')
  expect(sampleElement).toHaveTextContent('Hello, world!')

Jest and jsdom traps
--------------------

- The ``kolibri/urls`` mock resolves every route to ``'test'``; call ``urls.__echoUrls()`` to get ``/<name>/<args>`` and assert route names and args (``packages/kolibri/__mocks__/urls.js``).
- The ``kolibri/client`` mock resolves every call to one payload; ``__setPayload`` and ``__reset`` call ``mockReset``, which also clears ``mock.calls``, so set the payload before the code under test runs (``packages/kolibri/__mocks__/client.js``).
- A ``require('vue')`` inside ``jest.isolateModules`` loads a fresh Vue whose devtools tip ``console.info``\ s on a later tick, failing whichever test runs then; setup drains that timer only for the shared Vue (``packages/kolibri-jest-config/jest.conf/setup.js``).
- Fake timers do not move ``$formatRelative``: vue-intl 3.1.0 (``packages/kolibri/package.json``) captured ``Date.now`` at load (``vue-intl 3.1.0 dist/vue-intl.dev.js``); build fixtures as offsets from real time.
- Under ``en``, vue-intl's dev build, which Jest loads, always formats the source default message (``vue-intl 3.1.0 dist/vue-intl.dev.js``); to check a translation, ``Vue.registerMessages('ar', …)`` and ``Vue.setLocale('ar')``.
- Set the page URL with a single-star ``/* @jest-environment-options {"url": "…"} */`` docblock (a ``/**`` one fails ``jsdoc/check-tag-names``), as ``packages/kolibri-common/components/ConnectDevices/__tests__/ConnectDevices.spec.js`` does.
- Assigning ``window.location`` or ``location.href`` does not navigate in jsdom 26 unless only the hash changes, and its "Not implemented: navigation (except hash changes)" ``console.error`` fails the test (``jsdom 26.1.0``).
- jsdom resolves no ``var(--tokens-*)``: ``getComputedStyle`` and ``toHaveStyle`` see the ``var()`` string (``jsdom 26.1.0``).
- jsdom never loads an ``<img>`` and lays out nothing (``naturalWidth`` and ``getBoundingClientRect()`` are 0); stub them and dispatch ``load``, as ``packages/kolibri-common/components/SafeHTML/__tests__/Lightbox.spec.js`` does for ``naturalWidth`` and ``naturalHeight``.
- The jest-dom lint autofix (``packages/kolibri-format/eslint.config.mjs``) rewrites ``expect(el.style.display).toBe('')`` to ``toHaveStyle({ display: '' })``, which fails on any element jsdom gives a default ``display`` (``block`` for a ``div``); assert ``el.getAttribute('style')`` instead.
- ``windowIsSmall`` reads ``true`` until a frame after mount, since KDS starts the breakpoint at ``null`` (`useKResponsiveWindow/index.js:12,21 <https://github.com/learningequality/kolibri-design-system/blob/v5.9.0/lib/composables/useKResponsiveWindow/index.js#L12-L21>`__); pin it with ``jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow')``, as ``kolibri/plugins/device/frontend/views/__tests__/DeviceInfoPage.spec.js`` does.
- KDS 5.9.0 (``pnpm-workspace.yaml``):

  - ``KCard`` handles a click (emits ``click``, navigates) only within 200 ms of ``mousedown`` (`lib/cards/KCard.vue:556-571 <https://github.com/learningequality/kolibri-design-system/blob/v5.9.0/lib/cards/KCard.vue#L556-L571>`__): ``fireEvent.click`` does neither; use ``userEvent.click``.
  - ``KButton appearance="basic-link"`` renders an ``<a>`` with no ``href`` or ``role`` (`lib/buttons-and-links/KButton.vue:129-135 <https://github.com/learningequality/kolibri-design-system/blob/v5.9.0/lib/buttons-and-links/KButton.vue#L129-L135>`__): ``getByRole('button')`` misses it; see `#16037 <https://github.com/learningequality/kolibri/issues/16037>`__.
  - An autofocused ``KTextbox`` shows no ``invalidText`` until focused again (`lib/KTextbox/index.vue:216-218,261-269 <https://github.com/learningequality/kolibri-design-system/blob/v5.9.0/lib/KTextbox/index.vue#L216-L269>`__); pass ``showInvalidText``.
  - ``KModal`` stops Escape ``keyup`` propagation (`lib/KModal.vue:14 <https://github.com/learningequality/kolibri-design-system/blob/v5.9.0/lib/KModal.vue#L14>`__) and restores focus on a 0 ms timer at destroy (`:302 <https://github.com/learningequality/kolibri-design-system/blob/v5.9.0/lib/KModal.vue#L302>`__); move focus elsewhere with ``nextTick(() => setTimeout(...))``.

More References
---------------

The following are some resources that have greatly influenced the above described design philosphy as well as are great resources in themselves to learn more about frontend testing:

-  `Testing Library Documentation <https://testing-library.com/docs/>`__
-  `Vue Testing Library Documentation <https://testing-library.com/docs/vue-testing-library/api>`__
-  `Querying Methods <https://testing-library.com/docs/queries/about>`__
-  `Query Priorities <https://testing-library.com/docs/queries/about#priority>`__
-  `User Interaction Documentation <https://testing-library.com/docs/user-event/intro>`__
-  `Common Mistakes with Testing Library <https://kentcdodds.com/blog/common-mistakes-with-react-testing-library>`__
