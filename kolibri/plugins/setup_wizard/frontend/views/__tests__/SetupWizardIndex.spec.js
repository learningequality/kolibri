import { nextTick, ref } from 'vue';
import { fireEvent, render, screen } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import useKResponsiveWindow from 'kolibri-design-system/lib/composables/useKResponsiveWindow';
import { error } from 'kolibri/utils/appError';
import Lockr from 'lockr';
import { State } from 'xstate';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import { crossComponentTranslator } from 'kolibri/utils/i18n';
import { syncStrings } from 'kolibri-common/mixins/commonSyncElements';
import { UsePresets } from '../../constants';
import { wizardMachine } from '../../machines/wizardMachine';
import DefaultLanguageForm from '../onboarding-forms/DefaultLanguageForm';
import HowAreYouUsingKolibri from '../onboarding-forms/HowAreYouUsingKolibri';
import SetupWizardIndex from '../SetupWizardIndex';
import routes from '../../routes';
import { pageTitleStrings } from '../pageTitleStrings';

jest.mock('kolibri-design-system/lib/composables/useKResponsiveWindow');

const { setupWizardPageTitle$ } = pageTitleStrings;

const { howAreYouUsingKolibri$ } = syncStrings;
const { languageFormHeader$ } = crossComponentTranslator(DefaultLanguageForm);
const { continueAction$ } = coreStrings;

function renderWizard({ loading = false } = {}) {
  return render(SetupWizardIndex, { routes, store: { state: { loading, error: null } } });
}

describe('SetupWizardIndex', () => {
  beforeEach(() => {
    useKResponsiveWindow.mockImplementation(() => ({
      windowIsLarge: ref(true),
      windowIsSmall: ref(false),
    }));
    window.history.replaceState(null, '', '#/');
    localStorage.clear();
    document.title = '';
    error.value = null;
  });

  describe('SetupWizardIndex page title', () => {
    it('keeps the wizard title while an app error is set', async () => {
      renderWizard({ loading: true });
      await nextTick();
      expect(document.title).toBe(`${setupWizardPageTitle$()} - Kolibri`);
      error.value = 'boom';
      await nextTick();
      expect(document.title).toBe(`${setupWizardPageTitle$()} - Kolibri`);
    });
  });

  describe('SetupWizardIndex navigation', () => {
    const usageHeading = () => ({ name: howAreYouUsingKolibri$() });
    const languageHeading = () => ({ name: languageFormHeader$() });
    const continueButton = () => ({ name: continueAction$() });

    it('starts on the usage step when opened at the language URL', async () => {
      window.history.replaceState(null, '', '#/default-language');
      renderWizard();
      expect(await screen.findByRole('heading', usageHeading())).toBeInTheDocument();
    });

    it('returns to the usage step after a restored hash and allows continuing', async () => {
      renderWizard();
      await screen.findByRole('heading', usageHeading());
      const originalHistoryLength = window.history.length;
      const restored = new Promise(resolve => {
        window.addEventListener('popstate', resolve, { once: true });
      });
      window.location.replace('#/default-language');
      await restored;
      await nextTick();

      expect(window.location.hash).toBe('#/');
      expect(window.history.length).toBe(originalHistoryLength);
      expect(screen.getByRole('heading', usageHeading())).toBeInTheDocument();
      expect(screen.queryByRole('heading', languageHeading())).not.toBeInTheDocument();

      await fireEvent.click(screen.getByRole('button', continueButton()));
      expect(await screen.findByRole('heading', languageHeading())).toBeInTheDocument();
    });

    it('focuses the language step heading after Continue is pressed by keyboard', async () => {
      const user = userEvent.setup();
      renderWizard();
      await screen.findByRole('heading', usageHeading());
      screen.getByRole('button', continueButton()).focus();
      await user.keyboard('{Enter}');
      const heading = await screen.findByRole('heading', languageHeading());
      await nextTick();
      expect(heading).toHaveFocus();
    });

    it('keeps the language step after restoring the usage hash', async () => {
      renderWizard();
      await screen.findByRole('heading', usageHeading());
      await fireEvent.click(screen.getByRole('button', continueButton()));
      await screen.findByRole('heading', languageHeading());

      const restored = new Promise(resolve => {
        window.addEventListener('popstate', resolve, { once: true });
      });
      window.location.replace('#/');
      await restored;
      await nextTick();

      expect(window.location.hash).toBe('#/default-language');
      expect(screen.getByRole('heading', languageHeading())).toBeInTheDocument();
    });

    it('resumes the saved language step with empty route metadata', async () => {
      Lockr.set('savedState', State.from('defaultLanguage', wizardMachine.context));
      renderWizard();

      expect(await screen.findByRole('heading', languageHeading())).toBeInTheDocument();
    });

    it('starts fresh with the saved initialization marker', async () => {
      Lockr.set('savedState', 'initializeContext');
      renderWizard();

      expect(await screen.findByRole('heading', usageHeading())).toBeInTheDocument();
    });

    it('restores the saved group learning selection', async () => {
      const { groupLearningLabel$ } = crossComponentTranslator(HowAreYouUsingKolibri);
      Lockr.set(
        'savedState',
        State.from('howAreYouUsingKolibri', {
          ...wizardMachine.context,
          onMyOwnOrGroup: UsePresets.GROUP,
        }),
      );
      renderWizard();

      const groupLearningRadio = { name: new RegExp(groupLearningLabel$()) };
      expect(await screen.findByRole('radio', groupLearningRadio)).toBeChecked();
    });

    it('starts fresh when the saved state has no route', async () => {
      const savedState = State.from('onMyOwnOrGroupSetup', wizardMachine.context);
      Lockr.set('savedState', wizardMachine.resolveState(savedState));
      renderWizard();

      await screen.findByRole('heading', usageHeading());
      await fireEvent.click(screen.getByRole('button', continueButton()));
      expect(await screen.findByRole('heading', languageHeading())).toBeInTheDocument();
    });
  });
});
