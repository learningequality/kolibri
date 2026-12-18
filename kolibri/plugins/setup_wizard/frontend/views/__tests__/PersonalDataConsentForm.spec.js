import { render, screen, waitFor, fireEvent } from '@testing-library/vue';
import '@testing-library/jest-dom';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import PersonalDataConsentForm from '../onboarding-forms/PersonalDataConsentForm';
import { FooterMessageTypes } from '../../constants';

const { usageAndPrivacyLabel$, closeAction$ } = coreStrings;

function renderComponent() {
  return render(PersonalDataConsentForm, {
    baseElement: document.body,
    props: {
      footerMessageType: FooterMessageTypes.NEW_FACILITY,
    },
    provide: {
      wizardService: {
        state: {
          context: {},
        },
      },
    },
  });
}

describe('PersonalDataConsentForm', () => {
  it('does not show the privacy statement modal on initial render', () => {
    renderComponent();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  describe('initial focus', () => {
    beforeEach(() => {
      jest.useFakeTimers();
    });

    afterEach(() => {
      jest.useRealTimers();
    });

    it('focuses "Usage and privacy" when nothing holds focus, as on a reload', async () => {
      renderComponent();
      await jest.runAllTimersAsync();
      expect(screen.getByTestId('modal-open-button')).toHaveFocus();
    });

    it('waits past the keyup that submitted the previous form before focusing "Usage and privacy"', async () => {
      renderComponent();
      const button = screen.getByTestId('modal-open-button');
      await jest.advanceTimersByTimeAsync(100);
      expect(button).not.toHaveFocus();
      await jest.runAllTimersAsync();
      expect(button).toHaveFocus();
    });

    it('keeps focus on the heading focused after a navigation', async () => {
      renderComponent();
      const heading = screen.getByRole('heading', { level: 1 });
      heading.setAttribute('tabindex', '-1');
      heading.focus();
      await jest.runAllTimersAsync();
      expect(heading).toHaveFocus();
    });

    it('does not fail when the form is left before focusing', async () => {
      const { unmount } = renderComponent();
      unmount();
      await expect(jest.runAllTimersAsync()).resolves.toBeUndefined();
    });
  });

  it('opens the privacy statement modal when the user clicks "Usage and privacy"', async () => {
    renderComponent();
    fireEvent.click(screen.getByText(usageAndPrivacyLabel$()));
    await waitFor(() => {
      expect(screen.getByRole('dialog')).toBeInTheDocument();
    });
  });

  it('closes the privacy statement modal when the user clicks "Close"', async () => {
    renderComponent();
    fireEvent.click(screen.getByText(usageAndPrivacyLabel$()));
    await waitFor(() => {
      expect(screen.getByRole('dialog')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: closeAction$() }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
  });
});
