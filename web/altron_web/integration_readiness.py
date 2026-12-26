"""V26: Read-only integration readiness, no external requests or secret exposure."""
import argparse
import json
import os

REQUIRES = {
    'facebook_page':('ALTRON_FB_PAGE_ID','ALTRON_FB_PAGE_ACCESS_TOKEN'),
    'instagram_reels':('ALTRON_IG_USER_ID','ALTRON_IG_ACCESS_TOKEN','ALTRON_IG_MEDIA_HOST'),
    'youtube_private_upload':('ALTRON_YOUTUBE_ACCESS_TOKEN',),
    'google_calendar':('ALTRON_GOOGLE_CALENDAR_ACCESS_TOKEN',),
    'lever_employer_submissions':('ALTRON_LEVER_API_KEY','ALTRON_LEVER_SITE'),
}
MANUAL = ('linkedin_auto_apply','indeed_auto_apply','apna_auto_apply','workindia_auto_apply')
NOT_IMPLEMENTED = ('whatsapp_live_inbox','gmail_live_outbox','quora_live_publish','pinterest_live_publish')


def _has_value(value):
    if not isinstance(value,str) or len(value.strip())<5:return False
    v=value.strip().lower()
    return not any(x in v for x in ('replace_me','your_token','placeholder','changeme','example_token','<token>'))


def inspect(env=None):
    env=os.environ if env is None else env
    results={}
    for provider,keys in REQUIRES.items():
        missing=[key for key in keys if not _has_value(env.get(key))]
        results[provider]={'status':'not_configured' if missing else 'configured_unverified',
                           'missing_configuration':missing,'live_test_performed':False}
    for provider in MANUAL:
        results[provider]={'status':'manual_only','live_test_performed':False}
    for provider in NOT_IMPLEMENTED:
        results[provider]={'status':'not_implemented','live_test_performed':False}
    return {'release':'V26','live_actions_executed':False,'verified_provider_count':0,
            'providers':results,'note':'Having credentials is not proof of an authorized, working connection.'}


def main(argv=None):
    argparse.ArgumentParser(description='ALTRON read-only provider readiness').parse_args(argv)
    print(json.dumps(inspect(),indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
