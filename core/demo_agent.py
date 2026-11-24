from datetime import datetime,timedelta,timezone
from core.contracts import TripRequest
from core.facade import plan_trip,revise_trip

def main():
    r=TripRequest(start_date=datetime.now(timezone(timedelta(hours=8))).date()+timedelta(days=2),days=2,party_size=2,budget_twd=5000,preferences=['歷史文化','美食'])
    p=plan_trip(r); print(p.model_dump_json(indent=2))
    if p.status=='ok':
        q=TripRequest.model_validate({**r.model_dump(),'budget_twd':3500,'weather_override':{'date':r.start_date+timedelta(days=1),'condition':'rain','mode':'scenario'}})
        print(revise_trip(p,q).model_dump_json(indent=2))
if __name__=='__main__': main()
