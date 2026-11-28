import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowLeft, Upload } from 'lucide-react'
import Header from './Header'
import TagEditor from './TagEditor'
import { extractResumeSkills, saveSkills } from './api'
import type { UserProfile } from './api'

export default function Profile() {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [skills, setSkills] = useState<string[]>([])
  const [resume, setResume] = useState<File | null>(null)
  const [suggestions, setSuggestions] = useState<string[]>([])
  const [selectedSkills, setSelectedSkills] = useState<string[]>([])
  const [extracting, setExtracting] = useState(false)
  const [resumeError, setResumeError] = useState('')
  const [resumeStatus, setResumeStatus] = useState('')
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const navigate = useNavigate()
  const newSuggestions = suggestions.filter(
    (skill) => !skills.some((existing) => existing.toLowerCase() === skill.toLowerCase()),
  )
  const skillsToAdd = newSuggestions.filter((skill) => selectedSkills.includes(skill))

  useEffect(() => {
    const controller = new AbortController()

    async function loadUser() {
      try {
        const response = await fetch('/api/me', { signal: controller.signal })
        if (controller.signal.aborted) return
        if (response.status === 401) {
          navigate('/login', { replace: true })
          return
        }
        if (!response.ok) throw new Error('Could not load your profile.')
        const data: UserProfile = await response.json()
        if (!controller.signal.aborted) {
          setUser(data)
          setSkills(data.skills)
        }
      } catch {
        if (!controller.signal.aborted) setError('Could not load your profile. Please try again.')
      }
    }

    void loadUser()
    return () => controller.abort()
  }, [navigate])

  function updateSkills(values: string[]) {
    setSkills(values)
    setSaved(false)
  }

  async function extract() {
    if (!resume || extracting) return
    setResumeError('')
    setResumeStatus('')
    setSuggestions([])
    setSelectedSkills([])
    setExtracting(true)
    try {
      const found = await extractResumeSkills(resume, skills)
      setSuggestions(found)
      setSelectedSkills(found)
      setResumeStatus(found.length ? 'Choose the skills you want to add.' : 'No new skills found.')
    } catch (cause) {
      setResumeError(cause instanceof Error ? cause.message : 'Could not extract skills.')
    } finally {
      setExtracting(false)
    }
  }

  function addSelectedSkills() {
    if (!skillsToAdd.length || skills.length + skillsToAdd.length > 50) return
    updateSkills([...skills, ...skillsToAdd])
    setSuggestions([])
    setSelectedSkills([])
    setResumeStatus('Skills added. Save your profile to keep them.')
  }

  async function save() {
    if (!user || saving || extracting) return
    setSaving(true)
    setSaved(false)
    setError('')
    try {
      setSkills(await saveSkills(skills))
      setSaved(true)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save your skills. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="min-h-screen text-ink">
      <Header loggedIn={Boolean(user)} />
      <main className="mx-auto max-w-2xl px-5 pt-10 pb-16 sm:px-10 sm:pt-14">
        <Link to="/" className="inline-flex items-center gap-2 rounded-sm text-sm text-muted hover:text-accent">
          <ArrowLeft size={15} aria-hidden="true" /> Back to search
        </Link>
        <h1 className="mt-8 font-serif text-4xl tracking-tight">Your profile</h1>
        <p className="mt-3 text-sm leading-6 text-muted">Manage your skills and resume.</p>

        {user ? (
          <>
            <section aria-labelledby="account-heading" className="mt-10 flex flex-wrap items-center justify-between gap-5 border-b border-line pb-7">
              <div className="min-w-0">
                <h2 id="account-heading" className="text-base font-medium">Account</h2>
                <p className="mt-2 break-words text-sm">{user.email}</p>
              </div>
            </section>

            <form onSubmit={(event) => { event.preventDefault(); save() }}>
              <fieldset disabled={saving || extracting}>
                <section aria-labelledby="skills-heading" className="border-b border-line py-7">
                  <h2 id="skills-heading" className="text-base font-medium">Skills</h2>
                  <p className="mt-1 text-sm text-muted">Languages and tools you work with.</p>
                  <TagEditor id="profile-skill" label="Skills" values={skills} onChange={updateSkills} placeholder="e.g. Python or React" />
                </section>

                <section aria-labelledby="resume-heading" className="py-7">
                  <h2 id="resume-heading" className="text-base font-medium">Resume <span className="ml-2 text-xs font-normal text-muted">Optional</span></h2>
                  <p id="resume-help" className="mt-1 text-sm text-muted">Extract skills from a PDF. The file is discarded after processing.</p>
                  <div className="mt-4 flex flex-wrap items-center gap-4 rounded-lg border border-dashed border-line p-5">
                    <Upload size={21} strokeWidth={1.5} className="shrink-0 text-muted" aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <label htmlFor="resume" className="block text-sm">Choose a resume</label>
                      <p className="mt-1 text-xs text-muted">PDF up to 5 MB and 10 pages</p>
                    </div>
                    <input id="resume" type="file" accept=".pdf,application/pdf" aria-describedby="resume-help"
                      onChange={(event) => {
                        setResume(event.target.files?.[0] ?? null)
                        setSuggestions([])
                        setSelectedSkills([])
                        setResumeError('')
                        setResumeStatus('')
                      }}
                      className="w-full min-w-0 text-xs text-muted file:mr-3 file:cursor-pointer file:rounded-md file:border file:border-line file:bg-transparent file:px-3 file:py-2 file:text-ink" />
                    <button type="button" onClick={extract} disabled={!resume || extracting} className="rounded-md border border-line px-4 py-2 text-sm font-medium hover:border-accent disabled:opacity-50">
                      {extracting ? 'Extracting…' : 'Extract skills'}
                    </button>
                  </div>
                  <p role="status" className="mt-3 text-sm text-muted">{extracting ? 'Extracting skills…' : resumeStatus}</p>
                  {resumeError && <p role="alert" className="mt-3 text-sm text-red-800">{resumeError}</p>}
                  {newSuggestions.length > 0 && (
                    <fieldset className="mt-4">
                      <legend className="text-sm font-medium">Suggested skills</legend>
                      <div className="mt-2 flex flex-wrap gap-2">
                        {newSuggestions.map((skill) => (
                          <label key={skill} className="inline-flex items-center gap-2 rounded-full bg-surface px-3 py-1.5 text-sm">
                            <input type="checkbox" checked={selectedSkills.includes(skill)} onChange={(event) => {
                              const checked = event.target.checked
                              setSelectedSkills((current) => checked ? [...current, skill] : current.filter((item) => item !== skill))
                            }} />
                            {skill}
                          </label>
                        ))}
                      </div>
                      {skills.length + skillsToAdd.length > 50 && (
                        <p className="mt-2 text-sm text-muted">
                          {skills.length === 50 ? 'Remove an existing skill to add more.' : `Select up to ${50 - skills.length} more skills.`}
                        </p>
                      )}
                      <button type="button" onClick={addSelectedSkills} disabled={!skillsToAdd.length || skills.length + skillsToAdd.length > 50} className="mt-3 text-sm font-medium text-accent hover:underline disabled:opacity-50">
                        Add selected skills
                      </button>
                    </fieldset>
                  )}
                </section>

                <div className="mt-3 flex flex-wrap items-center gap-4">
                  <button type="submit" className="rounded-md bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50">{saving ? 'Saving...' : 'Save profile'}</button>
                  <p role="status" className="text-sm text-muted">{saved ? 'Profile saved' : ''}</p>
                </div>
              </fieldset>
            </form>
          </>
        ) : !error && <p role="status" className="mt-10 text-sm text-muted">Loading profile...</p>}
        {error && <p role="alert" className="mt-5 text-sm text-red-800">{error}</p>}
      </main>
    </div>
  )
}
