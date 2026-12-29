-- Fictional sandbox event. Only run on a development database.
insert into competitions(id,organization_id,name,state) values
('invitational','aypc','Alabama Young Programmer''s Competition','draft');
insert into competition_settings values ('invitational','{"rules":"Work with your registered teammates. Read standard input and print only the answer.","description":"River Valley Invitational · Training event"}');
insert into divisions(id,competition_id,name,eligibility) values
('novice','invitational','Novice','First season'),('advanced','invitational','Advanced','Open to all');
insert into teams(id,competition_id,division_id,name,school,invite,approved) values
('red','invitational','novice','Redstone Rovers','Cedar Grove High','DEMO-ROVERS',1),
('blue','invitational','novice','Byte Knights','Valley Academy','DEMO-KNIGHTS',1),
('gold','invitational','advanced','River Recursion','Magnolia Prep','DEMO-RIVER',1);
insert into problems values
('ferry','invitational','A',1,'{"code":"A","title":"Ferry Tickets","description":"Each ferry passenger needs **two tickets**. The captain already holds a stack of spare tickets. How many more tickets must the captain buy?","input_format":"Two integers, passengers and spare tickets.","output_format":"The number of additional tickets.","constraints":"Both numbers are between 0 and 10000.","difficulty":"Easy","points":100,"published":true,"practice":false,"examples":[{"stdin":"8 3","expected":"13"}],"divisions":["novice","advanced"]}','a,b=map(int,input().split())
print(max(0,2*a-b)) # MOCK_ACCEPT','python',current_timestamp),
('trail','invitational','B',2,'{"code":"B","title":"Trail Markers","description":"A hiking team passed a sequence of elevation markers. Find the largest uphill change between **consecutive** markers. Return zero if the path never climbs.","input_format":"One line of space-separated integers.","output_format":"Print the biggest climb.","constraints":"2 to 1000 markers, each between 0 and 900.","difficulty":"Medium","points":200,"published":true,"practice":false,"examples":[{"stdin":"5 3 9 10","expected":"6"}],"divisions":["novice","advanced"]}','a=list(map(int,input().split()))
print(max([0]+[y-x for x,y in zip(a,a[1:])])) # MOCK_ACCEPT','python',current_timestamp);
insert into problem_divisions values ('ferry','novice'),('trail','novice'),('ferry','advanced'),('trail','advanced');
insert into test_cases values ('f1','ferry','15 1','29',0),('f2','ferry','1 5','0',1),
('t1','trail','1 5 3 8','5',0),('t2','trail','9 4 2','0',1);
