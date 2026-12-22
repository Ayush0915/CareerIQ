import { describe, expect, it } from 'vitest'

import { classifyQuestion } from './InterviewPrep'

describe('classifyQuestion', () => {
  it.each([
    ['Can you walk us through how you would containerize a FastAPI application and deploy it to Kubernetes?', 'Technical'],
    ['Explain how you would optimize a PostgreSQL-backed billing platform for high write throughput.', 'Technical'],
    ['How do you use Redis for caching, and what invalidation strategies have you implemented?', 'Technical'],
    ['Tell me about a time you missed a deadline.', 'Behavioral'],
    ['Describe a situation where you mentored a junior engineer.', 'Leadership'],
    ['How do you handle disagreements with stakeholders on scope?', 'Leadership'],
    ['Imagine the billing service goes down on launch day. What would you do?', 'Situational'],
  ])('%s -> %s', (question, kind) => {
    expect(classifyQuestion(question)).toBe(kind)
  })
})
