import { CheckCircle2, Rocket, Send, XCircle } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, Button, Field, StatusPill, Textarea } from '@/components/ui';
import { Modal } from '@/components/ui/Modal';
import {
  transitionContent,
  type ContentWorkflowAction,
} from '@/services/api/endpoints/contentWorkflow';
import { ApiError } from '@/services/api/problem';
import type { ContentStatus } from '@/services/api/types';
import { hasPermission } from '@/services/auth/permissions';
import { useAuth } from '@/services/auth/useAuth';

const TONES: Record<ContentStatus, 'neutral' | 'warning' | 'info' | 'success'> = {
  draft: 'neutral',
  in_review: 'warning',
  approved: 'info',
  published: 'success',
};

/** Pastille du statut éditorial, libellée par l'i18n (`contentStatus.*`). */
export function ContentStatusPill({ status }: { status: ContentStatus }) {
  const { t } = useTranslation();
  return <StatusPill tone={TONES[status]}>{t(`contentStatus.${status}`)}</StatusPill>;
}

interface ContentWorkflowProps<T extends { id: string; status: ContentStatus; revision: number }> {
  basePath: string;
  entity: T;
  onUpdated: (entity: T) => void;
  size?: 'sm' | 'md';
}

/**
 * Actions du workflow du module `pages` sur un référentiel : soumettre,
 * approuver/rejeter, publier. Le serveur reste l'autorité RBAC ; ces boutons
 * ne font que masquer ce qui est hors droits.
 */
export function ContentWorkflowActions<T extends { id: string; status: ContentStatus; revision: number }>({
  basePath,
  entity,
  onUpdated,
  size = 'sm',
}: ContentWorkflowProps<T>) {
  const { t } = useTranslation();
  const { permissions } = useAuth();
  const [busy, setBusy] = useState<ContentWorkflowAction | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [comment, setComment] = useState('');
  const [commentError, setCommentError] = useState<string | null>(null);

  const canEdit = hasPermission(permissions, 'pages', 'edit');
  const canReview = hasPermission(permissions, 'pages', 'review');
  const canPublish = hasPermission(permissions, 'pages', 'publish');

  const run = async (action: ContentWorkflowAction, withComment?: string) => {
    setBusy(action);
    setProblem(null);
    try {
      const updated = await transitionContent<T>(basePath, entity.id, action, {
        revision: entity.revision,
        comment: withComment,
      });
      setRejectOpen(false);
      setComment('');
      onUpdated(updated);
    } catch (error) {
      const code = error instanceof ApiError ? error.problem.code : null;
      setProblem(
        code === 'AUTO_APPROVAL_FORBIDDEN'
          ? t('contentWorkflow.autoApproval')
          : error instanceof ApiError
            ? (error.problem.detail ?? t('contentWorkflow.error'))
            : t('contentWorkflow.error'),
      );
    } finally {
      setBusy(null);
    }
  };

  const submitReject = () => {
    if (!comment.trim()) {
      setCommentError(t('contentWorkflow.commentRequired'));
      return;
    }
    setCommentError(null);
    void run('reject', comment.trim());
  };

  const showSubmit = entity.status === 'draft' && canEdit;
  const showReview = entity.status === 'in_review' && canReview;
  const showPublish = entity.status === 'approved' && canPublish;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {showSubmit ? (
          <Button size={size} isLoading={busy === 'submit-review'} onClick={() => void run('submit-review')}>
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            {t('contentWorkflow.submit')}
          </Button>
        ) : null}
        {showReview ? (
          <>
            <Button size={size} isLoading={busy === 'approve'} onClick={() => void run('approve')}>
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              {t('contentWorkflow.approve')}
            </Button>
            <Button
              variant="secondary"
              size={size}
              onClick={() => {
                setRejectOpen(true);
                setCommentError(null);
              }}
            >
              <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
              {t('contentWorkflow.reject')}
            </Button>
          </>
        ) : null}
        {showPublish ? (
          <Button size={size} isLoading={busy === 'publish'} onClick={() => void run('publish')}>
            <Rocket className="h-3.5 w-3.5" aria-hidden="true" />
            {t('contentWorkflow.publish')}
          </Button>
        ) : null}
        {!showSubmit && !showReview && !showPublish ? (
          <span className="text-xs text-ink-muted">{t('contentWorkflow.none')}</span>
        ) : null}
      </div>

      {problem ? <Alert tone="danger" title={problem} /> : null}

      <Modal
        open={rejectOpen}
        onClose={() => setRejectOpen(false)}
        title={t('contentWorkflow.rejectTitle')}
        description={t('contentWorkflow.rejectDescription')}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setRejectOpen(false)}>
              {t('common.cancel')}
            </Button>
            <Button onClick={submitReject} isLoading={busy === 'reject'}>
              {t('contentWorkflow.reject')}
            </Button>
          </>
        }
      >
        <Field id="workflow-reject-comment" label={t('contentWorkflow.comment')} required hint={commentError ?? undefined}>
          <Textarea
            id="workflow-reject-comment"
            rows={4}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
          />
        </Field>
      </Modal>
    </div>
  );
}
