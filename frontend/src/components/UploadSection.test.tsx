import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import UploadSection from './UploadSection'

const pick = (input: HTMLElement, file: File) => fireEvent.change(input, { target: { files: [file] } })

describe('UploadSection', () => {
  it('says why a dropped file was refused', async () => {
    const { container } = render(<UploadSection onSubmit={vi.fn()} loading={false} />)
    pick(container.querySelector<HTMLInputElement>('input[type=file]')!, new File(['hi'], 'notes.txt', { type: 'text/plain' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/PDF or DOCX/)
  })

  it('clears the message once a valid resume is chosen', async () => {
    const { container } = render(<UploadSection onSubmit={vi.fn()} loading={false} />)
    const input = container.querySelector<HTMLInputElement>('input[type=file]')!
    pick(input, new File(['hi'], 'notes.txt', { type: 'text/plain' }))
    await screen.findByRole('alert')
    pick(input, new File(['%PDF-1.4'], 'cv.pdf', { type: 'application/pdf' }))
    await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
    expect(screen.getByText('cv.pdf')).toBeInTheDocument()
  })
})
