# 다른 망끼리 연결하기 (TURN 중계)

같은 와이파이면 브라우저끼리 바로 붙습니다. **서로 다른 망**이면 얘기가 다릅니다.

공유기(NAT)가 바깥에서 들어오는 연결을 막기 때문에, 양쪽 중 한쪽이라도 까다로운
방식(symmetric NAT)을 쓰면 **직통 경로가 아예 존재하지 않습니다.** 이때는 중간에서
데이터를 받아 넘겨주는 **TURN 중계 서버**를 거쳐야만 연결됩니다. STUN 으로는 안 됩니다.

| 상황 | 필요한 것 |
|---|---|
| 같은 와이파이 | 없음 (1~10ms) |
| 다른 망 · 양쪽 공유기가 협조적 | STUN 만 (20~80ms) |
| 다른 망 · 한쪽이라도 까다로움 | **TURN 필수** (중계 경유라 +20~50ms) |

게임에서 **설정 → 연결 진단**의 `중계(TURN)` 줄을 보면 중계 후보를 얻었는지,
중계로 붙었는지 알 수 있습니다.

## 1. 기본값 — 무료 공개 중계

아무것도 안 해도 무료 공개 중계가 켜져 있습니다. 다만:

* 언제든 막히거나 느려질 수 있습니다 (남의 서버입니다)
* 게임 데이터가 **제3자 서버를 지나갑니다**
* 인원이 많으면 대역폭 제한에 걸립니다

껐다 켜는 건 설정 → `다른 망끼리 연결` 에서 합니다.

## 2. 직접 띄우기 — coturn (권장)

VPS 하나면 됩니다. 확실하고, 데이터가 남의 서버를 안 지납니다.

```bash
sudo apt update && sudo apt install -y coturn
sudo sed -i 's/^#TURNSERVER_ENABLED/TURNSERVER_ENABLED/' /etc/default/coturn
```

`/etc/turnserver.conf` 를 아래 내용으로 바꿉니다. `내서버주소` 와 비밀번호만 고치세요.

```conf
listening-port=3478
tls-listening-port=5349

# 이 서버의 공인 IP (클라우드면 내부 IP 도 함께)
external-ip=1.2.3.4

realm=내서버주소
server-name=내서버주소

# 아이디/비밀번호 방식
lt-cred-mech
user=diep:여기에긴비밀번호

# 중계에 쓸 포트 범위 - 방화벽에서 UDP 로 열어야 합니다
min-port=49152
max-port=65535

# 사설망으로 중계 요청하는 것을 막는다 (기본 보안)
no-multicast-peers
denied-peer-ip=10.0.0.0-10.255.255.255
denied-peer-ip=172.16.0.0-172.31.255.255
denied-peer-ip=192.168.0.0-192.168.255.255

fingerprint
```

방화벽:

```bash
sudo ufw allow 3478/tcp
sudo ufw allow 3478/udp
sudo ufw allow 49152:65535/udp
sudo systemctl enable --now coturn
```

게임의 **설정** 에 넣습니다:

| 칸 | 값 |
|---|---|
| 직접 띄운 TURN 주소 | `turn:내서버주소:3478` |
| TURN 아이디 | `diep` |
| TURN 비밀번호 | 위에서 정한 비밀번호 |

각자 기기마다 한 번씩 넣어야 합니다 (브라우저에 저장됩니다).

> 회사/학교 방화벽이 UDP 를 막으면 `turn:내서버주소:443?transport=tcp` 로 TCP 를 쓰게
> 하는 편이 잘 통과합니다. coturn 이 443 을 쓰려면 그 포트를 열어두세요.

## 3. 그냥 서버를 쓰는 게 나은 경우

VPS 를 띄울 수 있다면 **TURN 대신 `server/` 를 띄우는 편이 낫습니다.**
어차피 같은 VPS 인데, TURN 은 데이터를 넘겨주기만 하고 판정은 여전히 호스트 브라우저가
합니다. `server/` 를 쓰면 서버가 판정까지 하므로 더 정확하고 인원 제한도 없습니다.
`deploy/cloudrun.md` 를 보세요.

TURN 이 의미 있는 경우는 **서버를 상시로 띄우기는 싫고, 가끔 친구랑 할 때만
브라우저끼리 붙이고 싶을 때** 입니다.
